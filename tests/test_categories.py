from urllib.parse import urlsplit

from .test_queue import CALL, CLOSE, ISSUE, QUEUE, QueueCase
from .test_counters import COUNTERS


class CategoryTests(QueueCase):
    def assign(self, counter, category, status=204):
        result = self.client.post(
            f"{COUNTERS}/{counter}/rename", json={"category": category}, headers=self.headers
        )
        self.assertEqual(result.status_code, status)

    def take_number(self, category):
        result = self.client.post(ISSUE, json={"category": category}, headers=self.headers)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json["category"], category)
        return urlsplit(result.json["link"]).fragment

    def test_independent_queues_and_privacy(self):
        self.assign(2, "Homeo")
        first = self.take_number("Normal")
        second = self.take_number("Homeo")
        self.take_number("Normal")
        self.assertEqual(self.post(CALL.format(2)).json["number"], 2)
        self.assertEqual(self.ticket(first)["status"], "waiting")
        self.assertEqual(self.ticket(second)["category"], "Homeo")
        self.post(CLOSE.format(2))
        self.assertEqual(self.post(CALL.format(2)).status_code, 409)
        self.assertEqual(self.post(CALL.format(1)).json["number"], 1)
        self.post(CLOSE.format(1))
        self.assertEqual(self.post(CALL.format(1)).json["number"], 3)
        self.assertEqual(self.client.get(QUEUE).json["waiting"], [])

    def test_shared_category_serializes_calls(self):
        self.assign(2, "Homeo")
        self.client.post(COUNTERS, json={"category": "  homeo "}, headers=self.headers)
        self.take_number("Normal")
        self.take_number("Homeo")
        self.take_number("Homeo")
        results = self.race([CALL.format(2), CALL.format(3)])
        self.assertCountEqual([r.json["number"] for r in results], [2, 3])
        self.assertEqual(self.post(CALL.format(1)).json["number"], 1)
        for path in ("/api/board", "/board"):
            self.assertNotIn("Homeo", self.client.get(path).text)
        self.assertEqual([c["number"] for c in self.client.get("/api/board").json["calls"]], [2, 3, 1])

    def test_missing_stale_and_unavailable_categories(self):
        self.assign(2, "Physio")
        self.assertEqual(self.post(ISSUE).status_code, 409)
        for value in ["", "Unused", None, 3, []]:
            result = self.client.post(ISSUE, json={"category": value}, headers=self.headers)
            self.assertEqual(result.status_code, 409)
        self.take_number("Physio")
        self.assign(2, "Normal", 409)
        self.assertEqual(self.post(COUNTERS + "/2/delete").status_code, 409)
        result = self.client.post(CALL.format(2), json={"category": "Normal"}, headers=self.headers)
        self.assertEqual(result.status_code, 409)
        self.assign(1, "physio")
        self.assertEqual(self.post(COUNTERS + "/2/delete").status_code, 204)
        self.start()
        self.assertEqual(self.post(CALL.format(1)).json["number"], 1)

    def test_invalid_categories(self):
        for name in ["", "  ", "X" * 33, [], None, "a\0b"]:
            self.assign(1, name, 400)
        self.assign(1, "കുട്ടികൾ")
        self.take_number("കുട്ടികൾ")
