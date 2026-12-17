"""등록 순서로 수정 회차를 정하고 비용을 원 단위로 계산한다."""
from datetime import date
from uuid import uuid4


def _required(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("필수 항목을 입력하세요.")
    return value.strip()


def create_project(name, client, free_count, fee):
    for value in (free_count, fee):
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError("무료 횟수와 단가는 0 이상의 정수여야 합니다.")
    return {
        "id": uuid4().hex,
        "name": _required(name),
        "client": _required(client),
        "free_count": free_count,
        "fee": fee,
        "revisions": [],
        "created_at": date.today().isoformat(),
    }


def add_revision(project, description, request_date=None):
    day = date.today() if request_date is None else date.fromisoformat(request_date)
    number = len(project["revisions"]) + 1
    free = number <= project["free_count"]
    revision = {
        "id": number,
        "request_date": day.isoformat(),
        "description": _required(description),
        "is_free": free,
        "amount": 0 if free else project["fee"],
        "approved": False,
    }
    project["revisions"].append(revision)
    return revision


def approve_revision(project, revision_id):
    for revision in project["revisions"]:
        if revision["id"] == revision_id:
            revision["approved"] = True
            return revision
    raise ValueError("해당 수정 회차가 없습니다.")


def summarize(project):
    pending = approved = 0
    for revision in project["revisions"]:
        if revision["approved"]:
            approved += revision["amount"]
        else:
            pending += revision["amount"]
    return {"pending": pending, "approved": approved, "total": pending + approved}
