import unittest
import os
import sys
from datetime import datetime, timedelta

# Ensure project root is in the path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.db_manager import DBManager

class TestPasswordRecoverySystem(unittest.TestCase):
    """
    Rigorously verifies the database-backed Password Recovery flow:
    - Tests registration and setting up a recovery token.
    - Tests looking up user by valid token.
    - Tests invalid tokens and expired tokens.
    - Tests password updates and automatic token invalidation / single-use check.
    """

    def setUp(self):
        # Setup clean isolated temporary test database
        self.test_db_path = os.path.join(os.path.dirname(__file__), "test_temp_recovery.db")
        if os.path.exists(self.test_db_path):
            try:
                os.remove(self.test_db_path)
            except OSError:
                pass
        self.db = DBManager(db_path=self.test_db_path)

    def tearDown(self):
        # Clean up database artifact
        if os.path.exists(self.test_db_path):
            try:
                os.remove(self.test_db_path)
            except OSError:
                pass

    def test_password_recovery_lifecycle(self):
        # 1. Register a user
        email = "recover_test@workspace.com"
        user_id = self.db.insert_user(
            full_name="Recovery User",
            email=email,
            password_hash="pbkdf2:sha256:260000$initial_hash"
        )
        self.assertIsNotNone(user_id, "User setup failed.")

        # 2. Assert no token exists initially
        user = self.db.get_user_by_id(user_id)
        self.assertIsNone(user.get("reset_token"))
        self.assertIsNone(user.get("reset_token_expiry"))

        # 3. Request password recovery (generates token and 30m expiry)
        token = "test-uuid-token-string"
        expiry_time = datetime.utcnow() + timedelta(minutes=30)
        expiry_str = expiry_time.strftime("%Y-%m-%d %H:%M:%S")

        success = self.db.set_user_reset_token(email, token, expiry_str)
        self.assertTrue(success, "Setting reset token failed.")

        # Verify token settings are saved correctly
        user = self.db.get_user_by_id(user_id)
        self.assertEqual(user["reset_token"], token)
        self.assertEqual(user["reset_token_expiry"], expiry_str)

        # 4. Lookup user by token
        found_user = self.db.get_user_by_reset_token(token)
        self.assertIsNotNone(found_user)
        self.assertEqual(found_user["id"], user_id)

        # Try a fake token, should fail
        not_found_user = self.db.get_user_by_reset_token("invalid-fake-token")
        self.assertIsNone(not_found_user)

        # 5. Check Token Expiries
        # 5a. Valid token expiry check (30 minutes from now)
        expiry_date = datetime.strptime(found_user["reset_token_expiry"], "%Y-%m-%d %H:%M:%S")
        self.assertFalse(expiry_date < datetime.utcnow(), "Token incorrectly evaluated as expired.")

        # 5b. Expired token expiry check (simulate token older than 30 mins)
        expired_expiry_time = datetime.utcnow() - timedelta(minutes=1)
        expired_expiry_str = expired_expiry_time.strftime("%Y-%m-%d %H:%M:%S")
        self.db.set_user_reset_token(email, token, expired_expiry_str)

        user_expired = self.db.get_user_by_reset_token(token)
        expiry_date_expired = datetime.strptime(user_expired["reset_token_expiry"], "%Y-%m-%d %H:%M:%S")
        self.assertTrue(expiry_date_expired < datetime.utcnow(), "Expired token incorrectly evaluated as active.")

        # Re-set token to be valid for final test
        self.db.set_user_reset_token(email, token, expiry_str)

        # 6. Perform successful password reset (must invalidate token immediately)
        new_hash = "pbkdf2:sha256:260000$new_password_hash"
        self.db.update_user_password(user_id, new_hash)

        # Assert password hash is updated
        updated_user = self.db.get_user_by_id(user_id)
        self.assertEqual(updated_user["password_hash"], new_hash)

        # Assert token is invalidated and set to None / Null
        self.assertIsNone(updated_user.get("reset_token"))
        self.assertIsNone(updated_user.get("reset_token_expiry"))

        # Assert accessing via token now yields None (Preventing Used Token reuse)
        reused_token_user = self.db.get_user_by_reset_token(token)
        self.assertIsNone(reused_token_user)

if __name__ == "__main__":
    unittest.main()
