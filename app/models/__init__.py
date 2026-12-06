"""Modelos ORM."""

from app.models.app_config import AppConfigModel
from app.models.base import Base
from app.models.finding import FindingModel
from app.models.scan import Scan

__all__ = ["AppConfigModel", "Base", "FindingModel", "Scan"]
