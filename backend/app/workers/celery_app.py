from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

celery = Celery("studio", broker=get_settings().redis_url, backend=get_settings().redis_url,
                include=["app.workers.tasks"])
celery.conf.update(
    task_acks_late=True,                 # re-deliver if a worker dies mid-task
    worker_prefetch_multiplier=1,
    task_routes={
        "app.workers.tasks.run_item": {"queue": "agents"},
        "app.workers.tasks.resume_item": {"queue": "agents"},
        "app.workers.tasks.start_run": {"queue": "agents"},
        "app.workers.tasks.dispatch_due_posts": {"queue": "publish"},
        "app.workers.tasks.publish_queued_job": {"queue": "publish"},
        "app.workers.tasks.sync_metrics": {"queue": "sync"},
    },
    beat_schedule={
        "dispatch-due-posts": {"task": "app.workers.tasks.dispatch_due_posts", "schedule": 60.0},
        "sync-metrics": {"task": "app.workers.tasks.sync_metrics", "schedule": crontab(minute=17, hour="*/3")},
    },
    timezone="UTC",
)
