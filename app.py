import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal
from typing_extensions import TypedDict

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, with_config

app = FastAPI(title="Музыкальные произведения")
DB = os.getenv("DB_PATH", "music.db")
Sort = Literal["id", "title", "artist", "genre", "duration", "year"]


class Work(BaseModel):
    # Пробелы по краям удаляются до проверки длины.
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=100)
    artist: str = Field(min_length=1, max_length=100)
    genre: str = Field(min_length=1, max_length=50)
    duration: int = Field(gt=0, description="Длительность в секундах")
    year: int = Field(ge=1, le=9999)


# Поля разрешено пропускать, но передавать null нельзя.
@with_config(ConfigDict(str_strip_whitespace=True, extra="forbid",
                        json_schema_extra={"minProperties": 1,
                                           "examples": [{"duration": 230}]}))
class WorkPatch(TypedDict, total=False):
    title: Annotated[str, Field(min_length=1, max_length=100)]
    artist: Annotated[str, Field(min_length=1, max_length=100)]
    genre: Annotated[str, Field(min_length=1, max_length=50)]
    duration: Annotated[int, Field(gt=0, description="Секунды")]
    year: Annotated[int, Field(ge=1, le=9999)]


class Record(Work):
    id: int


@contextmanager
def connection():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


# Начальные записи добавляются только при создании таблицы.
with connection() as db:
    db.execute("BEGIN IMMEDIATE")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                      "AND name='works'").fetchone():
        db.execute("""CREATE TABLE works (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT, artist TEXT, genre TEXT,
            duration INTEGER, year INTEGER)""")
        db.executemany("INSERT INTO works VALUES(NULL,?,?,?,?,?)", [
            ("Рассвет", "Полюс", "Поп", 210, 2022),
            ("Маяк", "Волна", "Рок", 240, 2020),
            ("Снег", "Иней", "Джаз", 180, 2024)])


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/works", response_model=list[Record])
def catalog(sort: Sort = "id", order: Literal["asc", "desc"] = "asc"):
    # Имена столбцов и направление ограничены списками Literal.
    with connection() as db:
        sql = f"SELECT * FROM works ORDER BY {sort} {order}, id"
        return [dict(row) for row in db.execute(sql)]


@app.get("/works/stats")
def statistics():
    with connection() as db:
        result = {}
        for key in ("id", "duration", "year"):
            sql = (f"SELECT MIN({key}) AS min, AVG({key}) AS avg, "
                   f"MAX({key}) AS max FROM works")
            result[key] = dict(db.execute(sql).fetchone())
        return result


def find(db, work_id):
    row = db.execute("SELECT * FROM works WHERE id=?", (work_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Произведение не найдено")
    return dict(row)


@app.get("/works/{work_id}", response_model=Record)
def read(work_id: int):
    with connection() as db:
        return find(db, work_id)


@app.post("/works", status_code=201, response_model=Record)
def add(work: Work):
    with connection() as db:
        sql = """INSERT INTO works VALUES
                 (NULL,:title,:artist,:genre,:duration,:year)"""
        cursor = db.execute(sql, work.model_dump())
        return find(db, cursor.lastrowid)


@app.put("/works/{work_id}", response_model=Record)
def replace(work_id: int, work: Work):
    # Идентификатор остаётся прежним при замене данных.
    with connection() as db:
        sql = """UPDATE works SET title=:title, artist=:artist,
                 genre=:genre, duration=:duration, year=:year WHERE id=:id"""
        db.execute(sql, dict(work.model_dump(), id=work_id))
        return find(db, work_id)


@app.patch("/works/{work_id}", response_model=Record,
           summary="Частично обновить произведение",
           responses={404: {"description": "Произведение не найдено"}})
def patch_work(work_id: int, changes: WorkPatch):
    """Передайте одно или несколько полей. Остальные сохранятся.

    Например, {"duration": 230} меняет только длительность в секундах.
    Пустой объект, null, изменение id и неизвестные поля дают ошибку 422.
    В ответе возвращается вся обновлённая запись.
    """
    if not changes:
        raise HTTPException(422, "Укажите хотя бы одно поле")
    # Имена разрешены схемой WorkPatch, значения передаются параметрами.
    columns = ", ".join(f"{key}=:{key}" for key in changes)
    with connection() as db:
        db.execute(f"UPDATE works SET {columns} WHERE id=:id",
                   dict(changes, id=work_id))
        return find(db, work_id)


@app.delete("/works/{work_id}", status_code=204)
def remove(work_id: int):
    with connection() as db:
        cursor = db.execute("DELETE FROM works WHERE id=?", (work_id,))
        if not cursor.rowcount:
            raise HTTPException(404, "Произведение не найдено")
    return Response(status_code=204)
