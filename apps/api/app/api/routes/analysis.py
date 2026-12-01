"""Lifecycle-engine analysis of a flag (see services/analysis.py)."""

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import get_or_404
from app.models.flag import Flag
from app.schemas.analysis import AnalyzeRequest, FlagAnalysisResponse, FlagAnalysisSummary, FlagVerdictSummary
from app.services import analysis
from app.services.github import GitHubClientFactory, get_github_client_factory

router = APIRouter(tags=["Lifecycle analysis"])


@router.post("/flags/{flag_id}/analysis", response_model=FlagAnalysisResponse, status_code=201,
             summary="Run the lifecycle engine for a flag")
def run_analysis(flag_id: str, payload: AnalyzeRequest = Body(default_factory=AnalyzeRequest),
                 db: Session = Depends(get_db),
                 make_gh: GitHubClientFactory = Depends(get_github_client_factory)):
    row = analysis.run(db, get_or_404(db, Flag, flag_id, "Flag"), use_llm=payload.use_llm, make_gh=make_gh)
    db.commit()
    db.refresh(row)
    return row


@router.get("/flags/{flag_id}/analysis", response_model=FlagAnalysisResponse | None,
            summary="Latest lifecycle analysis of a flag (null if it has never been analyzed)")
def latest_analysis(flag_id: str, db: Session = Depends(get_db)):
    return analysis.latest(db, get_or_404(db, Flag, flag_id, "Flag").id)


@router.get("/flags/{flag_id}/analyses", response_model=list[FlagAnalysisSummary], summary="Analysis history of a flag")
def analysis_history(flag_id: str, db: Session = Depends(get_db)):
    return analysis.history(db, get_or_404(db, Flag, flag_id, "Flag").id)


@router.get("/flag-verdicts", response_model=list[FlagVerdictSummary], tags=["Flags"],
            summary="Latest active/useful verdict for every analyzed flag")
def flag_verdicts(db: Session = Depends(get_db)):
    return analysis.latest_per_flag(db)
