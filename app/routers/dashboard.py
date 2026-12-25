from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.stats import dashboard_stats
from ..web import render

router = APIRouter()


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db)):
    return render(request, "dashboard.html", s=dashboard_stats(db))
