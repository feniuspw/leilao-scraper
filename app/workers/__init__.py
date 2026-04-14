from app.workers.classify import ClassificationWorker
from app.workers.detail import DetailWorker
from app.workers.persist import PersistWorker
from app.workers.route import RouteWorker
from app.workers.update import UpdateWorker


__all__ = ["ClassificationWorker", "DetailWorker", "PersistWorker", "RouteWorker", "UpdateWorker"]
