import os

os.environ['APP_ENV'] = 'production'
from .settings import *  # noqa: F403,F401
