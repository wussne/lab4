import os
import tempfile
import unittest
from fastapi.testclient import TestClient

# Отдельная база для тестов, данные пользователя не затрагиваются.
folder = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = os.path.join(folder.name, "test.db")
from app import app

c = TestClient(app)
song = dict(title="Орбита", artist="Север", genre="Рок", duration=270, year=2026)


class MusicTests(unittest.TestCase):
    def test_sort(self):
        rows = c.get("/works").json()
        for field in rows[0]:
            for order in ["asc", "desc"]:
                url = f"/works?sort={field}&order={order}"
                expected = sorted(rows, key=lambda x: x[field],
                                  reverse=order == "desc")
                self.assertEqual(c.get(url).json(), expected)

    def test_crud(self):
        r = c.post("/works", json=song)
        self.assertEqual(r.status_code, 201)
        url = "/works/" + str(r.json()["id"])
        self.assertEqual(c.get(url).json(), r.json())
        updated = dict(song, duration=250)
        for _ in range(2):
            self.assertEqual(c.put(url, json=updated).json()["duration"], 250)
        self.assertEqual(c.get(url).json()["duration"], 250)
        self.assertEqual(c.delete(url).status_code, 204)
        self.assertEqual(c.get(url).status_code, 404)

    def test_stats(self):
        data = c.get("/works/stats").json()
        self.assertEqual(data["duration"], dict(min=180, avg=210, max=240))
        self.assertEqual(data["year"], dict(min=2020, avg=2022, max=2024))
        self.assertEqual(data["id"], dict(min=1, avg=2, max=3))

    def test_validation(self):
        for bad in [dict(duration=0), dict(title=" "), dict(year=-1)]:
            r = c.post("/works", json=dict(song, **bad))
            self.assertEqual(r.status_code, 422)
        self.assertEqual(c.get("/works?sort=bad").status_code, 422)
        self.assertEqual(c.delete("/works/999").status_code, 404)
        self.assertEqual(c.put("/works/999", json=song).status_code, 404)
