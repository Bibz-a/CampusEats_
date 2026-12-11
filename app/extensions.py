from flask_login import LoginManager
from flask_socketio import SocketIO
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()
# Threading mode works with the Werkzeug dev server and with gunicorn --threads.
socketio = SocketIO(async_mode="threading")
