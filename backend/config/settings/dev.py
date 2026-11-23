"""Local development. Email is written to files (mocked); nothing is sent."""

from .base import *  # noqa: F403
from .base import env_bool

DEBUG = env_bool("DJANGO_DEBUG", True)
