import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app import create_app


class TournamentPaymentFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": str(Path(self.temp_dir.name) / "test.sqlite3"),
            "OLAMENT_ADMIN_NAME": "Test Admin",
            "OLAMENT_ADMIN_EMAIL": "admin@test.local",
            "OLAMENT_ADMIN_PASSWORD": "admin-password",
            "TOURNAMENT_LISTING_FEE": "100.00",
            "TOURNAMENT_PAYMENT_URL": "upi://pay?pa=admin%40ybl&pn=Test+Admin&am=100&cu=INR",
        })
        self.organizer = self.app.test_client()
        response = self.organizer.post("/api/auth/register", json={
            "display_name": "Test Organizer",
            "email": "organizer@test.local",
            "password": "organizer-password",
            "role": "organizer",
        })
        self.assertEqual(response.status_code, 201)

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_tournament(self, **overrides):
        data = {
            "title": "Test Cup",
            "game": "Valorant",
            "platform": "PC",
            "play_mode": "Online",
            "starts_at": (datetime.now() + timedelta(days=3)).isoformat(timespec="minutes"),
            "capacity": 16,
            "transaction_reference": "UPI-TEST-123",
        }
        data.update(overrides)
        return self.organizer.post("/api/tournaments", json=data)

    def admin_client(self):
        client = self.app.test_client()
        response = client.post("/api/auth/login", json={
            "email": "admin@test.local",
            "password": "admin-password",
        })
        self.assertEqual(response.status_code, 200)
        return client

    def test_create_requires_reference_and_uses_admin_fee(self):
        missing_reference = self.create_tournament(transaction_reference="")
        self.assertEqual(missing_reference.status_code, 400)
        self.assertEqual(self.organizer.get("/api/tournaments").json["tournaments"], [])

        response = self.create_tournament(amount="1.00", payment_url="https://attacker.example")
        self.assertEqual(response.status_code, 201)
        tournament_id = response.json["id"]
        details = self.organizer.get(f"/api/tournaments/{tournament_id}")
        self.assertEqual(details.json["tournament"]["status"], "pending_payment")
        self.assertEqual(self.organizer.get("/api/tournaments").json["tournaments"], [])

        player = self.app.test_client()
        self.assertEqual(player.post("/api/auth/register", json={
            "display_name": "Test Player",
            "email": "player@test.local",
            "password": "player-password",
            "role": "player",
        }).status_code, 201)
        self.assertEqual(player.get(f"/api/tournaments/{tournament_id}").status_code, 404)
        self.assertEqual(player.post(f"/api/tournaments/{tournament_id}/join").status_code, 404)

        admin = self.admin_client()
        payment = admin.get("/api/admin").json["payments"][0]
        self.assertEqual(payment["amount"], "100.00")
        self.assertEqual(payment["currency"], "INR")
        self.assertEqual(payment["method"], "UPI")
        self.assertEqual(payment["tournament_id"], tournament_id)

    def test_approval_publishes_tournament(self):
        created = self.create_tournament()
        tournament_id = created.json["id"]
        admin = self.admin_client()
        payment_id = admin.get("/api/admin").json["payments"][0]["id"]

        response = admin.patch(f"/api/admin/payments/{payment_id}", json={"status": "approved"})
        self.assertEqual(response.status_code, 200)
        tournaments = self.organizer.get("/api/tournaments").json["tournaments"]
        self.assertEqual([item["id"] for item in tournaments], [tournament_id])

    def test_admin_can_reopen_rejected_payment_and_approve_it(self):
        created = self.create_tournament()
        tournament_id = created.json["id"]
        admin = self.admin_client()
        payment_id = admin.get("/api/admin").json["payments"][0]["id"]

        rejected = admin.patch(
            f"/api/admin/payments/{payment_id}", json={"status": "rejected"}
        )
        self.assertEqual(rejected.status_code, 200)
        reopened = admin.patch(
            f"/api/admin/payments/{payment_id}", json={"status": "pending"}
        )
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(
            self.organizer.get("/api/dashboard").json["tournaments"][0]["payment_status"],
            "pending",
        )

        approved = admin.patch(
            f"/api/admin/payments/{payment_id}", json={"status": "approved"}
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(
            [item["id"] for item in self.organizer.get("/api/tournaments").json["tournaments"]],
            [tournament_id],
        )
        reopen_approved = admin.patch(
            f"/api/admin/payments/{payment_id}", json={"status": "pending"}
        )
        self.assertEqual(reopen_approved.status_code, 409)

    def test_tournament_entry_payment_accepts_upi_link(self):
        unsafe_link = self.create_tournament(
            entry_fee="50 INR",
            payment_url="javascript:alert(1)",
        )
        self.assertEqual(unsafe_link.status_code, 400)

        response = self.create_tournament(
            entry_fee="50 INR",
            payment_url="upi://pay?pa=organizer%40ybl&pn=Test+Organizer&am=50&cu=INR",
        )
        self.assertEqual(response.status_code, 201)
        details = self.organizer.get(f"/api/tournaments/{response.json['id']}")
        self.assertEqual(
            details.json["tournament"]["payment_url"],
            "upi://pay?pa=organizer%40ybl&pn=Test+Organizer&am=50&cu=INR",
        )

    def test_rejected_payment_can_be_resubmitted_before_publication(self):
        created = self.create_tournament()
        tournament_id = created.json["id"]
        admin = self.admin_client()
        first_payment_id = admin.get("/api/admin").json["payments"][0]["id"]
        self.assertEqual(
            admin.patch(
                f"/api/admin/payments/{first_payment_id}", json={"status": "rejected"}
            ).status_code,
            200,
        )

        dashboard = self.organizer.get("/api/dashboard").json
        self.assertEqual(dashboard["tournaments"][0]["payment_status"], "rejected")
        retry = self.organizer.post(
            f"/api/organizer/tournaments/{tournament_id}/payment",
            json={"transaction_reference": "UPI-TEST-456"},
        )
        self.assertEqual(retry.status_code, 201)
        self.assertEqual(self.organizer.get("/api/tournaments").json["tournaments"], [])

        self.assertEqual(
            admin.patch(
                f"/api/admin/payments/{retry.json['id']}", json={"status": "approved"}
            ).status_code,
            200,
        )
        self.assertEqual(
            [item["id"] for item in self.organizer.get("/api/tournaments").json["tournaments"]],
            [tournament_id],
        )


if __name__ == "__main__":
    unittest.main()
