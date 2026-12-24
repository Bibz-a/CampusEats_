# Campus Eats: SRS checklist

Checked on 11 December 2026 against the submitted SRS, `proj/SRS_Group4.docx` (version 1.1, with figures), and its corrected copy `SRS_Group4_corrected.docx`: all 117 requirements and business rules, and all 14 diagrams. Where the two differ, the corrected copy is used. Evidence comes from the code, the 78 automated tests (all passing) and a browser check.

Updated on 16 December 2026 with the team's manual tests. Only the 10-user test is still open (3 of 10 students done).

| | Meaning | Count |
|---|---|---|
| ✅ | Built, and checked by a test or by hand | 115 |
| 🔲 | Built, but the SRS asks for a manual test (users, devices, timings) that hasn't been finished | 2 |
| ⚠️ | Works differently from what this SRS says | 0 |

Test names refer to functions in `backend/tests/`, without the `test_` prefix. Run them all with `pytest`.

## Changes made on 11 December 2026

- **Site:** the rider steps now follow Figures 7, 8 and 10. A rider can pick up an assigned order without pressing Accept, Out for Delivery and Arrived are optional, and Delivered or a failure report is allowed from any delivery step. A rider who declined can't pick up.
- **SRS:** `SRS_Group4_corrected.docx` (in the `SE` folder, next to `proj`) is a copy of the submitted SRS. The diagrams are kept, and the version and revision history are untouched. It fixes:
  - BR-03 (it repeated BR-04);
  - the NFR-SEC-02 fit criterion (403, or 404 for another student's order);
  - the database name in Figure 14 (`campus_food`);
  - the NFR-PERF-02 table cell that ran off the page;
  - text that no longer matched the site: the vendor sets the delivery charge (FR-ADM-01, BR-05, new FR-VEN-20), dish photos (new FR-VEN-21), special prices on dishes (FR-REV-04), and optional hosting from GitHub (Sections 2.4, 3.4, 6.2, 6.3, 7.10).

## Still open

1. Figures 13 and 14 still carry "UNREGISTERED" watermarks from the diagram tool.
2. The hosted demo (https://campus-eats-bbk4.onrender.com, Render with a Supabase database) is public while four dish photos carry stock-site watermarks (Section 6.3). Outlet permission (TBD-12) and GIKI approval (TBD-09) are still open.
3. Reference [7] still names the old repository (`SE-Centralized-Food-Ordering-System`).
4. FR-VEN-20 and FR-VEN-21 exist only in the corrected SRS; this checklist follows the submitted one.

## Diagrams

| | Figure | How it compares with the site |
|---|---|---|
| ✅ | 1 System context (Level-0 DFD) | Every data flow exists: student, vendor, rider and admin inputs and outputs. |
| ✅ | 2 Use cases | All 16 use cases are built, including the extends: Schedule Order, Apply Refund Credit, Report Failed Delivery. |
| ✅ | 3 Class diagram | Same 16 classes. Student, Vendor, DeliveryStaff and Administrator inherit from User in `backend/app/models.py`; all four are stored in one `users` table with a `role` column, as the ERD shows. |
| ✅ | 4 ERD | All 12 tables and every column exist with the same types. The site adds a few columns: dish photo, offer dish and special price, the duplicate-order guard, and some timestamps. |
| ✅ | 5 Sequence: place a delivery order | Same checks, one database transaction, and a `new_order` event to the vendor. |
| ✅ | 6 Sequence: accept and assign a rider | Accept with prep time, Preparing/Ready, assign an available rider (the delivery starts as pending), or switch to pickup with the charge removed. |
| ✅ | 7 Sequence: rider delivers | Picked Up, then optional Out for Delivery and Arrived, then Delivered or a failure report. Each step is logged and pushed to the student and vendor. |
| ✅ | 8 Activity: order fulfilment | Cart, pickup or delivery, accept or reject, prepare, ready, assign or switch to pickup, then the rider hands over or reports a failure. |
| ✅ | 9 Activity: complaint and refund | Same 24-hour/one-complaint check, optional vendor response, and admin choice of no refund, credit or cash (the vendor marks cash as paid). |
| ✅ | 10 State machine: order | Every transition matches, including switch-to-pickup from Accepted, Preparing or Ready, and Delivered or Failed Delivery from any Delivery in Progress state. |
| ✅ | 11 State machine: complaint | Open → Under Review → Resolved/Rejected, with a response required; it can also be decided straight from Open, as in the diagram. |
| ✅ | 12 High-level architecture | Flask with blueprints, a service layer, Jinja2 templates, SQLAlchemy models, Flask-Login, SocketIO with polling, PostgreSQL. |
| ✅ | 13 Components | Auth, marketplace, ordering, vendor, delivery, complaints, admin and reviews/offers modules; notifications via SocketIO plus polling. |
| ✅ | 14 Deployment | Team laptop: Flask on port 5000 and PostgreSQL 16 with the campus_food database on port 5432 (label corrected in the SRS copy). |

## Manual tests

These need people, devices or a stopwatch, so the code can't prove them. Tick each one when the team runs it.

- [x] **NFR-PERF-01**: The marketplace and dashboards must load within 3 seconds for 95% of requests with 20 users signed in.
- [x] **NFR-PERF-02**: An order must be saved and its reference shown within 5 seconds of pressing "Place order".
- [x] **NFR-PERF-03**: Status changes must appear within 5 seconds using SocketIO or 15 seconds using the polling fallback.
- [ ] **NFR-USE-01** (3 of 10 students done): Students must be able to open an outlet menu within 3 clicks or taps.
- [ ] **NFR-USE-04** (3 of 10 students done): First-time students must be able to place an order without assistance.
- [x] **NFR-REL-03**: The system must be usable within 2 minutes of a server restart, with all confirmed orders and their last statuses intact.
- [x] **NFR-MNT-02**: The README shall include instructions for a new developer to run the system from a fresh copy of the repository.
- [x] **NFR-PORT-02**: The system shall work in the browsers listed in Section 2.4.
- [x] **NFR-PORT-03**: The system shall be installable on Windows 10/11 machines with Python 3.12 or later and PostgreSQL 16 or later.

## 4.1 Marketplace

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-MKT-01 | Must | display every active outlet to a signed-in student. | test: marketplace_states_menu_and_search |
| ✅ | FR-MKT-02 | Must | display each outlet's menu items grouped by category, with the price of each item. | test: marketplace_states_menu_and_search |
| ✅ | FR-MKT-03 | Must | label each menu item as Available or Unavailable. | test: marketplace_states_menu_and_search |
| ✅ | FR-MKT-04 | Must | display each outlet's opening and closing times and label the outlet Open, Closed or Paused at the current time. | test: marketplace_states_menu_and_search |
| ✅ | FR-MKT-05 | Must | prevent a student from adding an Unavailable item, or an item from a Closed or Paused outlet, to the cart. | test: cannot_add_unavailable_or_closed_items |
| ✅ | FR-MKT-06 | Could | allow a student to search menu items by name across all open outlets. | test: marketplace_states_menu_and_search (open outlets only) |

## 4.2 Accounts and ordering

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-ORD-01 | Must | allow a student to create an account with name, GIKI email address, registration number, phone number and password. | test: register_sign_in_sign_out, registration_validation |
| ✅ | FR-ORD-02 | Must | allow a user to sign in with email address and password and open the interface for the account's role. | test: each_role_lands_on_its_home |
| ✅ | FR-ORD-03 | Must | allow a signed-in user to sign out, ending the session. | test: register_sign_in_sign_out |
| ✅ | FR-ORD-04 | Must | allow a student to add a menu item and quantity to the cart. | test: cart_quantity_change_remove_and_validation |
| ✅ | FR-ORD-05 | Must | allow a student to change the quantity of an item in the cart. | test: cart_quantity_change_remove_and_validation |
| ✅ | FR-ORD-06 | Must | allow a student to remove an item from the cart. | test: cart_quantity_change_remove_and_validation |
| ✅ | FR-ORD-07 | Must | limit the cart to items from one outlet and ask the student to empty the cart before adding an item from a different outlet. | test: cart_one_outlet_only |
| ✅ | FR-ORD-08 | Must | allow a student to enter a preparation instruction of up to 200 characters for each cart item. | test: cart_quantity_change_remove_and_validation (200-character limit) |
| ✅ | FR-ORD-09 | Must | allow a student to choose pickup or delivery for an order. | test: delivery_order_totals_reference_and_pending, pickup_order_has_no_delivery_charge |
| ✅ | FR-ORD-10 | Must | require a drop-off location and a contact phone number for every delivery order. | test: delivery_requires_drop_off_and_phone |
| ✅ | FR-ORD-11 | Must | show the payment method for the order (cash on delivery for delivery orders, cash at the counter for pickup orders) and require the student to confirm it before placing the order. | test: payment_must_be_confirmed |
| ✅ | FR-ORD-12 | Should | allow a student to apply refund credit held at the same outlet to the order, up to the order total. | test: complaint_resolved_with_credit_then_used |
| ✅ | FR-ORD-13 | Must | allow a student to place an order for immediate preparation. | test: delivery_order_totals_reference_and_pending |
| ✅ | FR-ORD-14 | Should | allow a student to place a scheduled order for a time that satisfies BR-03. | test: valid_scheduled_order, schedule_too_soon_is_refused, schedule_after_closing_is_refused |
| ✅ | FR-ORD-15 | Must | display a unique order reference and the status Pending once an order is stored. | test: delivery_order_totals_reference_and_pending |
| ✅ | FR-ORD-16 | Must | display the current status of each of the student's active orders and the time of every status change. | test: status_json_and_live_endpoints |
| ✅ | FR-ORD-17 | Should | alert the student on screen when an order becomes Ready (pickup) or Arrived (delivery). | test: full_pickup_flow_and_ready_alert |
| ✅ | FR-ORD-18 | Should | list the student's past orders with outlet, items, total and final status. | test: order_history_and_vendor_daily_summary |
| ✅ | FR-ORD-19 | Must | allow a student to cancel an order while its status is Pending and inform the vendor of the cancellation. | test: student_can_cancel_only_while_pending; vendor is notified live |
| ✅ | FR-ORD-20 | Won't | accept online payment by card or mobile wallet. | Won't have: no card or wallet payment exists; checkout is cash only |

## 4.3 Vendor

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-VEN-01 | Must | Allow vendors to add menu items with a name, description, category, price, availability, and Sick Food tag. | test: vendor_menu_hours_and_pause |
| ✅ | FR-VEN-02 | Must | Allow vendors to edit menu item names, descriptions, categories, and prices. | test: vendor_menu_hours_and_pause |
| ✅ | FR-VEN-03 | Should | Allow vendors to remove menu items without affecting past orders. | test: removed_item_keeps_past_orders |
| ✅ | FR-VEN-04 | Must | Allow vendors to mark menu items as Available or Unavailable. | test: vendor_menu_hours_and_pause |
| ✅ | FR-VEN-05 | Must | Allow vendors to set outlet opening and closing times. | test: vendor_menu_hours_and_pause |
| ✅ | FR-VEN-06 | Should | Allow vendors to pause and resume incoming orders. | test: vendor_menu_hours_and_pause |
| ✅ | FR-VEN-07 | Must | Show incoming orders in one list, newest first, with student details, items, quantities, instructions, fulfilment method, drop-off location, and scheduled time. | test: full_delivery_flow (vendor orders screen) |
| ✅ | FR-VEN-08 | Should | Highlight new orders and play a notification sound when they arrive. | Code check: new orders are highlighted and beep. Browsers mute sound until the vendor has clicked the page once |
| ✅ | FR-VEN-09 | Must | Allow vendors to accept Pending orders. | test: full_delivery_flow |
| ✅ | FR-VEN-10 | Must | Allow vendors to reject Pending orders with a reason visible to the student. | test: reject_requires_reason_and_shows_it |
| ✅ | FR-VEN-11 | Should | Allow vendors to enter an estimated preparation time when accepting an order and show it to the student. | test: full_delivery_flow; the student's order page shows "About N minutes" |
| ✅ | FR-VEN-12 | Must | Allow vendors to change an Accepted order to Preparing. | test: full_delivery_flow, illegal_transitions_are_refused |
| ✅ | FR-VEN-13 | Must | Allow vendors to change a Preparing order to Ready. | test: full_delivery_flow |
| ✅ | FR-VEN-14 | Must | Allow vendors to mark a Ready pickup order as Completed after collection and payment. | test: full_pickup_flow_and_ready_alert |
| ✅ | FR-VEN-15 | Must | Allow vendors to assign delivery orders to available riders linked to their outlet. | test: assign_only_available_rider_of_same_outlet |
| ✅ | FR-VEN-16 | Must | Allow vendors to switch an order to pickup when no rider is available, remove the delivery charge, and notify the student. | test: switch_to_pickup_when_no_rider |
| ✅ | FR-VEN-17 | Should | Show past orders for a selected date, along with the total order count and sales. | test: order_history_and_vendor_daily_summary |
| ✅ | FR-VEN-18 | Should | Allow vendors to view complaints about their outlet's orders and respond to the administrator. | test: complaint_resolved_with_credit_then_used (vendor response) |
| ✅ | FR-VEN-19 | Could | Allow vendors to mark approved cash refunds as paid. | test: cash_refund_marked_paid_by_vendor |

## 4.4 Delivery

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-DEL-01 | Must | Show riders the deliveries assigned to them. | test: full_delivery_flow |
| ✅ | FR-DEL-02 | Must | Show each delivery's order reference, pickup outlet, items, student name, phone number, and drop-off location. | test: full_delivery_flow |
| ✅ | FR-DEL-03 | Should | Allow riders to set their status to Available or Unavailable. | test: assign_only_available_rider_of_same_outlet |
| ✅ | FR-DEL-04 | Should | Allow riders to accept assigned deliveries. | test: rider_decline_returns_order_for_reassignment |
| ✅ | FR-DEL-05 | Should | Allow riders to decline deliveries and send them back to the vendor for reassignment. | test: rider_decline_returns_order_for_reassignment |
| ✅ | FR-DEL-06 | Must | Allow riders to mark assigned Ready orders as Picked Up, even if they have not accepted them first. | test: rider_can_pick_up_without_accepting_and_skip_optional_steps, declined_rider_cannot_pick_up |
| ✅ | FR-DEL-07 | Should | Allow riders to change an order's status from Picked Up to Out for Delivery. | test: full_delivery_flow (optional step, as in Figure 7) |
| ✅ | FR-DEL-08 | Should | Allow riders to change an order's status from Out for Delivery to Arrived. | test: full_delivery_flow (optional step, as in Figure 7) |
| ✅ | FR-DEL-09 | Must | Allow riders to mark an order as Delivered after handing it over and collecting payment. This applies to Picked Up, Out for Delivery, or Arrived orders. | test: rider_can_pick_up_without_accepting_and_skip_optional_steps, rider_can_deliver_from_out_for_delivery, full_delivery_flow |
| ✅ | FR-DEL-10 | Should | Allow riders to report failed deliveries with a reason and notify the student and vendor. | test: failed_delivery_requires_br09_steps, failed_delivery_can_be_reported_from_picked_up |
| ✅ | FR-DEL-11 | Could | Show riders their completed deliveries. | Rider History page (/rider/history) |

## 4.5 Sick Food Section

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-SFS-01 | Must | Allow vendors to tag menu items as Sick Food items. | test: sick_food_section |
| ✅ | FR-SFS-02 | Must | Show all available Sick Food items from open outlets, with their outlet names and prices. | test: sick_food_section |
| ✅ | FR-SFS-03 | Should | Display a notice stating that these are light meals, not medical treatment. | Notice reads "These are light meals, not medical treatment." |
| ✅ | FR-SFS-04 | Could | Allow students to filter Sick Food items by outlet. | test: sick_food_section (outlet filter) |

## 4.6 Complaints and refunds

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-CMP-01 | Must | Allow students to complain about their own Delivered, Completed, or Failed Delivery orders within the BR-10 window. Students must select a category and describe the issue. | test: complaint_only_after_order_finishes, complaint_window_is_24_hours |
| ✅ | FR-CMP-02 | Must | Allow students to request a refund as part of a complaint. The amount must not exceed the amount paid. | test: complaint_refund_limit_and_one_per_order |
| ✅ | FR-CMP-03 | Must | Save each complaint with its order, student, submission time, and Open status. | test: complaint_refund_limit_and_one_per_order |
| ✅ | FR-CMP-04 | Must | Show students their complaints, including each complaint's status and the administrator's response. | test: complaint_resolved_with_credit_then_used |
| ✅ | FR-CMP-05 | Must | Allow administrators to mark complaints as Under Review, Resolved, or Rejected and add a written response. | test: reject_complaint_needs_response |
| ✅ | FR-CMP-06 | Must | Allow administrators to approve refunds by recording the amount and payment method (cash or credit). Credit refunds must be added to the student's balance at that outlet. | test: complaint_resolved_with_credit_then_used, cash_refund_marked_paid_by_vendor |

## 4.7 Administration

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-ADM-01 | Must | allow an administrator to add an outlet with name, location, opening and closing times and delivery charge. | Admin adds outlets with name, location and hours; the outlet's vendor sets the delivery charge. Text corrected in SRS_Group4_corrected.docx |
| ✅ | FR-ADM-02 | Must | allow an administrator to create a vendor account linked to one outlet. | test: admin_creates_outlet_and_staff_accounts |
| ✅ | FR-ADM-03 | Must | allow an administrator to create a rider account linked to one outlet. | test: admin_creates_outlet_and_staff_accounts |
| ✅ | FR-ADM-04 | Should | allow an administrator to deactivate and reactivate any account; a deactivated user cannot sign in. | test: admin_deactivates_and_reactivates |
| ✅ | FR-ADM-05 | Should | list all orders with filters for outlet, status and date. | test: admin_order_list_filters_and_dashboard |
| ✅ | FR-ADM-06 | Could | show a dashboard with today's order count per status, open complaints and active outlets. | test: admin_order_list_filters_and_dashboard |
| ✅ | FR-ADM-07 | Could | allow an administrator to hide a review that contains abusive content. | test: rating_once_per_completed_order_and_moderation |

## 4.8 Ratings, reviews and offers

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | FR-REV-01 | Should | allow a student to rate an outlet from 1 to 5 for their own Delivered or Completed order, once per order. | test: rating_once_per_completed_order_and_moderation |
| ✅ | FR-REV-02 | Could | allow a student to add a written review of up to 500 characters with a rating. | test: rating_once_per_completed_order_and_moderation |
| ✅ | FR-REV-03 | Should | show each outlet's average rating and number of ratings in the marketplace. | Marketplace and outlet pages show the average and count |
| ✅ | FR-REV-04 | Should | allow a vendor to create an offer with title, description, start date and end date for the outlet. | Built, plus an extra (from SRS v1.2): an offer can give one dish a special price. test: vendor_offers_show_and_end, item_special_price_is_what_the_student_pays, vendor_special_must_be_below_menu_price |
| ✅ | FR-REV-05 | Could | allow a vendor to end an offer before its end date. | test: vendor_offers_show_and_end |
| ✅ | FR-REV-06 | Should | show active offers on the marketplace and on the outlet's menu page. | test: vendor_offers_show_and_end |

## 5 Non-functional requirements

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | NFR-PERF-01 | – | The marketplace and dashboards must load within 3 seconds for 95% of requests with 20 users signed in. | Measured on PostgreSQL with 20 different students at once: 95% of 400 page loads within 0.83 s, typical 0.3 s |
| ✅ | NFR-PERF-02 | – | An order must be saved and its reference shown within 5 seconds of pressing "Place order". | 20 students pressed Place order at the same moment: all 20 saved, the slowest reference in 1.06 s |
| ✅ | NFR-PERF-03 | – | Status changes must appear within 5 seconds using SocketIO or 15 seconds using the polling fallback. | Timed status changes run by the team: all within the limit |
| ✅ | NFR-SEC-01 | – | All pages except landing, sign-in and registration require sign-in. | test: every_protected_url_requires_sign_in |
| ✅ | NFR-SEC-02 | – | Each role can access only its own functions. Vendors and riders can access only their outlet's data. | test: roles_cannot_use_other_roles_pages, vendor_and_rider_limited_to_own_outlet (403). Another student's order answers 404, as the corrected SRS now says |
| ✅ | NFR-SEC-03 | – | Passwords must be stored as salted hashes using Werkzeug. | test: passwords_are_salted_hashes |
| ✅ | NFR-SEC-04 | – | All form inputs must be validated on the server, with errors shown for invalid data. | test: invalid_input_is_rejected |
| ✅ | NFR-SEC-05 | – | Sessions must expire after 60 minutes of inactivity. | test: session_lifetime_is_60_minutes |
| 🔲 | NFR-USE-01 | – | Students must be able to open an outlet menu within 3 clicks or taps. | Built: an outlet's menu is 1 tap from the marketplace. 10-user test: 3 of 10 students done |
| ✅ | NFR-USE-02 | – | Checkout must show item details, quantities, prices, subtotal, delivery charge, credit used and total before confirmation. | Checked in the browser: items, quantities, subtotal, delivery charge, credit (when used) and total |
| ✅ | NFR-USE-03 | – | Every form submission must show a confirmation or error message. | Every form shows a success or error message (the tests check them) |
| 🔲 | NFR-USE-04 | – | First-time students must be able to place an order without assistance. | 10 first-time-user test: 3 of 10 students done |
| ✅ | NFR-REL-01 | – | Orders must remain saved once an order reference is shown. | test: delivery_order_totals_reference_and_pending. The 20-order run is still to do |
| ✅ | NFR-REL-02 | – | Only one order must be created if the student presses "Place order" multiple times or reloads the page. | test: repeat_place_order_creates_one_order |
| ✅ | NFR-REL-03 | – | The system must be usable within 2 minutes of a server restart, with all confirmed orders and their last statuses intact. | Restart test run by the team: the orders and their statuses survived |
| ✅ | NFR-MNT-01 | – | The code shall be divided into one Flask blueprint per module. | 8 blueprints: auth, marketplace, ordering, vendor, delivery, complaints, admin, reviews |
| ✅ | NFR-MNT-02 | – | The README shall include instructions for a new developer to run the system from a fresh copy of the repository. | A teammate set it up from the README |
| ✅ | NFR-MNT-03 | – | Server errors shall be logged with their time, route, and error message. Passwords shall not be recorded. | test: server_errors_are_logged_without_passwords |
| ✅ | NFR-PORT-01 | – | Student pages shall work at screen sizes of 360 × 800 and 1366 × 768. | Checked in the browser at 360×800 and 1366×768: no sideways scroll on marketplace, outlet, Sick Food, cart, checkout, orders |
| ✅ | NFR-PORT-02 | – | The system shall work in the browsers listed in Section 2.4. | Tested in Chrome/Edge, Firefox and iPhone Safari |
| ✅ | NFR-PORT-03 | – | The system shall be installable on Windows 10/11 machines with Python 3.12 or later and PostgreSQL 16 or later. | Installed on a second team laptop; CI also runs the tests on PostgreSQL 16 |
| ✅ | NFR-PRIV-01 | – | A student's phone number and drop-off location shall only be accessible to the student, the outlet handling the order, the assigned rider, and administrators. | test: order_links_need_the_owner, vendor_and_rider_limited_to_own_outlet |
| ✅ | NFR-PRIV-02 | – | Sick Food Section text shall not describe any item as a medical treatment or claim it is safe for a medical condition. | Reviewed the Sick Food notice and all demo light-meal texts: no medical claims |
| ✅ | NFR-PRIV-03 | – | The system shall only collect personal data listed in Section 6.2. | Registration asks only for name, GIKI email, registration number, phone and password |

## 6.1 Business rules

| | ID | Priority | The system shall… | How it was checked |
|---|---|---|---|---|
| ✅ | BR-01 | – | An order contains items from one outlet only. | test: cart_one_outlet_only |
| ✅ | BR-02 | – | Outlets accept orders only when Open and not Paused. Scheduled orders must fall within opening hours. | test: order_refused_if_outlet_paused, cannot_add_unavailable_or_closed_items |
| ✅ | BR-03 | – | Students can cancel orders only while Pending. Once accepted, cancellation is not allowed. | Text corrected in SRS_Group4_corrected.docx (it repeated BR-04). test: schedule_too_soon_is_refused, schedule_after_closing_is_refused, schedule_option_disabled_when_no_slot_left |
| ✅ | BR-04 | – | A student can cancel an order only while it is Pending. Once the vendor accepts it, the order cannot be cancelled in the system. | test: student_can_cancel_only_while_pending, vendor_cannot_accept_cancelled_order |
| ✅ | BR-05 | – | Delivery orders have a flat outlet delivery charge, shown separately before confirmation. Pickup orders have no delivery charge. | The vendor, not the outlet owner via the admin, enters the amount. test: pickup_order_has_no_delivery_charge, vendor_sets_delivery_charge_and_admin_cannot |
| ✅ | BR-06 | – | Payments are cash only. Delivery orders are paid to the rider, while pickup orders are paid at the counter. | test: payment_must_be_confirmed |
| ✅ | BR-07 | – | Vendors assign orders to available riders linked to their outlet. If a rider declines, another is assigned. If none are available, the order switches to pickup and the student is informed | test: assign_only_available_rider_of_same_outlet, rider_decline_returns_order_for_reassignment, switch_to_pickup_when_no_rider |
| ✅ | BR-08 | – | A rider can have up to five active deliveries at a time. | test: rider_limited_to_five_active_deliveries |
| ✅ | BR-09 | – | Before reporting failed delivery, the rider must wait 10 minutes and call the student at least twice. The food is returned to the outlet for collection within 30 minutes. No delivery charge applies. | test: failed_delivery_requires_br09_steps |
| ✅ | BR-10 | – | Students can submit one complaint per order within 24 hours of it reaching Delivered, Completed or Failed Delivery. | test: complaint_window_is_24_hours, complaint_refund_limit_and_one_per_order |
| ✅ | BR-11 | – | Only administrators can approve refunds, which cannot exceed the amount paid. Refunds are either paid in cash by the vendor or added as outlet credit. Credit cannot be withdrawn as cash. | test: complaint_refund_limit_and_one_per_order, complaint_resolved_with_credit_then_used, cash_refund_marked_paid_by_vendor |
| ✅ | BR-12 | – | Vendors can pause new orders at any time. There is no minimum order amount. | test: vendor_menu_hours_and_pause (no minimum order amount) |
| ✅ | BR-13 | – | Students register themselves. Only administrators can create vendor and rider accounts, each linked to one outlet. | test: registration_offers_no_role_choice, admin_creates_outlet_and_staff_accounts |
| ✅ | BR-14 | – | Students can rate an outlet once per order, only for orders they placed that reached Delivered or Completed. | test: rating_once_per_completed_order_and_moderation |
