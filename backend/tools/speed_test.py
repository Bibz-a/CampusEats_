"""Speed tests for NFR-PERF-01 and NFR-PERF-02, run against a local copy of the app on PostgreSQL.

PERF-01: 20 different signed-in students load pages at the same time.
PERF-02: 20 different students press Place order at the same moment.
"""
import concurrent.futures as cf
import re
import statistics
import sys
import threading
import time

import requests

B = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5003"
PASSWORD = "demo1234"
STUDENTS = [f"u2024{n}@giki.edu.pk" for n in list(range(101, 111)) + list(range(201, 211))]

# Keep a copy of everything printed in test_results/speed_latest.txt (overwritten each run)
# and add the PERF lines to test_results/history.log.
import atexit
import os
from datetime import datetime

RESULTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "test_results"))
STARTED = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class _Keep:
    def __init__(self, stream, buffer):
        self.stream, self.buffer = stream, buffer

    def write(self, text):
        self.stream.write(text)
        self.buffer.append(text)

    def flush(self):
        self.stream.flush()


_output = []
sys.stdout = _Keep(sys.stdout, _output)
sys.stderr = _Keep(sys.stderr, _output)


@atexit.register
def _save_output():
    text = "".join(_output)
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(os.path.join(RESULTS_DIR, "speed_latest.txt"), "w", encoding="utf-8") as f:
        f.write(f"CampusEats speed test, {STARTED}\nAgainst: {B}\n\n{text}")
    perf = [line.strip() for line in text.splitlines() if line.startswith("PERF")]
    with open(os.path.join(RESULTS_DIR, "history.log"), "a", encoding="utf-8") as f:
        for line in perf or ["did not finish, see speed_latest.txt"]:
            f.write(f"{STARTED}  speed   {line}\n")


def csrf(html):
    return re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html).group(1)


def sign_in(email):
    s = requests.Session()
    # The demo data has u2024101-110. Register u2024201-210 the first time; after that they just sign in.
    if email.startswith("u20242"):
        page = s.get(B + "/register").text
        reg_no = email[1:8]
        r = s.post(B + "/register", data={
            "csrf_token": csrf(page), "name": f"Speed test {reg_no}", "email": email, "reg_no": reg_no,
            "phone": "0300" + reg_no, "password": PASSWORD, "password_confirm": PASSWORD})
        if "Sign out" in r.text:
            return s
    page = s.get(B + "/signin").text
    r = s.post(B + "/signin", data={"csrf_token": csrf(page), "email": email, "password": PASSWORD})
    assert "Sign out" in r.text, f"sign-in failed for {email}"
    return s


def pct(values, p):
    values = sorted(values)
    return values[max(0, int(round(p * len(values))) - 1)]


def summary(name, times):
    return (f"{name}: n={len(times)}, median {statistics.median(times) * 1000:.0f} ms, "
            f"95th {pct(times, .95) * 1000:.0f} ms, max {max(times) * 1000:.0f} ms")


with cf.ThreadPoolExecutor(20) as ex:
    users = list(ex.map(sign_in, STUDENTS))
print(f"signed in {len(users)} different students")

# Pick an outlet that is open now and a dish that can be ordered.
menu_page, outlet_id, item_id = None, None, None
for o in sorted(set(re.findall(r'href="/outlets/(\d+)"', users[0].get(B + "/marketplace").text))):
    page = users[0].get(f"{B}/outlets/{o}").text
    if "is closed" in page:
        continue
    for form in re.findall(r'<form[^>]*action="/cart/add".*?</form>', page, re.S):
        m = re.search(r'name="item_id" value="(\d+)"', form)
        if m and "disabled" not in form:
            outlet_id, item_id = o, m.group(1)
            break
    if item_id:
        break
assert item_id, "no open outlet with an orderable dish"
print(f"ordering dish {item_id} at outlet {outlet_id}")

# ---- NFR-PERF-01 ----------------------------------------------------------------
PAGES = ["/marketplace", f"/outlets/{outlet_id}", "/orders", "/sick-food", "/profile"]
LOADS_EACH = 20


def browse(i):
    s, out = users[i], []
    for k in range(LOADS_EACH):
        t = time.perf_counter()
        r = s.get(B + PAGES[(i + k) % len(PAGES)])
        out.append((time.perf_counter() - t, r.status_code))
    return out


start = time.perf_counter()
with cf.ThreadPoolExecutor(20) as ex:
    results = [x for part in ex.map(browse, range(20)) for x in part]
wall = time.perf_counter() - start
times = [t for t, _ in results]
codes = sorted({c for _, c in results})
print(summary("PERF-01 page loads", times) + f", status codes {codes}, within 3 s: "
      f"{sum(t <= 3 for t in times)}/{len(times)} ({sum(t <= 3 for t in times) / len(times):.0%}), "
      f"took {wall:.1f} s in total")

# ---- NFR-PERF-02 ----------------------------------------------------------------
forms = []
for s in users:
    cart = s.get(B + "/cart").text
    s.post(B + "/cart/add", data={"csrf_token": csrf(cart), "item_id": item_id, "qty": 1, "instruction": ""})
    page = s.get(B + "/checkout").text
    forms.append({"csrf_token": csrf(page),
                  "token": re.search(r'name="token" value="([^"]+)"', page).group(1),
                  "charge_seen": re.search(r'name="charge_seen" value="([^"]*)"', page).group(1),
                  "fulfilment": "pickup", "when": "now"})

go = threading.Barrier(20)


def place(i):
    go.wait()  # all 20 press Place order at the same moment
    t = time.perf_counter()
    r = users[i].post(B + "/checkout", data=forms[i])
    dt = time.perf_counter() - t
    m = re.search(r"Order (GK-[A-Z0-9]+) placed", r.text)
    return dt, (m.group(1) if m else None)


with cf.ThreadPoolExecutor(20) as ex:
    placed = list(ex.map(place, range(20)))
otimes = [t for t, _ in placed]
refs = [r for _, r in placed if r]
print(summary("PERF-02 Place order to reference", otimes) + f", references shown: {len(refs)}/20, "
      f"distinct: {len(set(refs))}, within 5 s: {sum(t <= 5 for t in otimes)}/20")

# Cancel the test orders so the data stays clean.
cancelled = 0
for i, (_, ref) in enumerate(placed):
    if ref:
        page = users[i].get(f"{B}/orders/{ref}").text
        users[i].post(f"{B}/orders/{ref}/cancel", data={"csrf_token": csrf(page)})
        cancelled += 1
print(f"cancelled {cancelled} test orders")
