import uuid

from fastapi import APIRouter

from app.agents import runs
from app.api.deps import CurrentUser, Db, Limit, Offset
from app.api.v1.schemas import (
    CourseIn,
    CourseOut,
    CoursePage,
    CoursePatch,
    SemesterIn,
    SemesterOut,
    SemesterPage,
    SemesterPatch,
)
from app.db.models import Course, Semester
from app.services import academics, materials

router = APIRouter(tags=["academics"])


@router.get("/semesters")
def list_semesters(
    user: CurrentUser, db: Db, limit: Limit = 50, offset: Offset = 0
) -> SemesterPage:
    rows, total = academics.list_semesters(db, user.id, limit, offset)
    return SemesterPage(items=[SemesterOut.model_validate(r) for r in rows], total=total)


@router.post("/semesters", status_code=201, response_model=SemesterOut)
def create_semester(body: SemesterIn, user: CurrentUser, db: Db) -> Semester:
    return academics.save_semester(db, Semester(user_id=user.id), body.model_dump())


@router.patch("/semesters/{semester_id}", response_model=SemesterOut)
def update_semester(
    semester_id: uuid.UUID, body: SemesterPatch, user: CurrentUser, db: Db
) -> Semester:
    semester = academics.get_semester(db, user.id, semester_id)
    return academics.save_semester(db, semester, body.model_dump(exclude_unset=True))


@router.delete("/semesters/{semester_id}", status_code=204)
def delete_semester(semester_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    semester = academics.get_semester(db, user.id, semester_id)
    folders = academics.file_folders(db, user.id, semester.id)
    finished = runs.ids(db, user.id, Course.semester_id == semester.id)
    db.delete(semester)
    materials.clean_files(db, user.id, folders)
    runs.forget(finished)


@router.get("/courses")
def list_courses(
    user: CurrentUser,
    db: Db,
    semester_id: uuid.UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> CoursePage:
    rows, total = academics.list_courses(db, user.id, semester_id, limit, offset)
    return CoursePage(items=[CourseOut.model_validate(r) for r in rows], total=total)


@router.post("/courses", status_code=201, response_model=CourseOut)
def create_course(body: CourseIn, user: CurrentUser, db: Db) -> Course:
    return academics.save_course(db, Course(user_id=user.id), body.model_dump())


@router.get("/courses/{course_id}", response_model=CourseOut)
def read_course(course_id: uuid.UUID, user: CurrentUser, db: Db) -> Course:
    return academics.get_course(db, user.id, course_id)


@router.patch("/courses/{course_id}", response_model=CourseOut)
def update_course(course_id: uuid.UUID, body: CoursePatch, user: CurrentUser, db: Db) -> Course:
    course = academics.get_course(db, user.id, course_id)
    return academics.save_course(db, course, body.model_dump(exclude_unset=True))


@router.delete("/courses/{course_id}", status_code=204)
def delete_course(course_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    course = academics.get_course(db, user.id, course_id)
    finished = runs.ids(db, user.id, Course.id == course.id)
    db.delete(course)
    materials.clean_files(db, user.id, [f"{user.id}/{course_id}/"])
    runs.forget(finished)
