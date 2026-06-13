import unittest
import os
import sqlite3
import sys

# Ensure project root is in the path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.db_manager import DBManager

class TestMultiUserSecurityIsolation(unittest.TestCase):
    """
    Test scenario verifying multi-user data isolation:
    - User A registers and uploads a collection.
    - User B registers and logs in.
    - Rigorously assert that User B CANNOT see User A's collections, reports, api details, scripts, or recommendations.
    - Assert User A can still retrieve their own data smoothly.
    """

    def setUp(self):
        # Setup clean isolated temporary test database
        self.test_db_path = os.path.join(os.path.dirname(__file__), "test_temp_isolation.db")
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

    def test_multi_user_isolation(self):
        # 1. Register User A and User B
        user_a_id = self.db.insert_user(
            full_name="User Alpha",
            email="alpha@workspace.com",
            password_hash="pbkdf2:sha256:260000$mock_hash_alpha"
        )
        self.assertIsNotNone(user_a_id, "User A provisioning failed.")

        user_b_id = self.db.insert_user(
            full_name="User Beta",
            email="beta@workspace.com",
            password_hash="pbkdf2:sha256:260000$mock_hash_beta"
        )
        self.assertIsNotNone(user_b_id, "User B provisioning failed.")

        # 2. User A uploads a collection and generates associated child entities
        col_id = self.db.insert_collection(
            collection_name="Alpha Core Services",
            file_name="alpha_api_collection.json",
            uploaded_by="alpha@workspace.com",
            total_apis=2,
            status="Completed",
            user_id=user_a_id
        )
        self.assertIsNotNone(col_id, "User A collection insertion failed.")

        # Insert API Details under User A
        api_1_id = self.db.insert_api_details(
            collection_id=col_id,
            api_name="Get User Profile",
            method="GET",
            endpoint="/api/v1/profile",
            headers="[]",
            request_body="",
            query_params="[]",
            user_id=user_a_id
        )
        self.assertIsNotNone(api_1_id, "API details insertion failed.")

        # Generate script for API 1
        script_id = self.db.insert_script(
            api_id=api_1_id,
            script_name="test_get_user_profile.py",
            script_content="def test_get_user_profile(): assert 1 == 1",
            user_id=user_a_id
        )
        self.assertIsNotNone(script_id, "Script insertion failed.")

        # Generate recommendation for API 1
        rec_id = self.db.insert_recommendation(
            api_id=api_1_id,
            recommendation="Positive Test: Assert status 200 on profile retrieval",
            recommendation_type="Positive",
            user_id=user_a_id
        )
        self.assertIsNotNone(rec_id, "Recommendation insertion failed.")

        # Generate testcase for API 1
        tc_id = self.db.insert_testcase(
            api_id=api_1_id,
            testcase_name="Profile Success Path",
            testcase_type="Positive",
            expected_result="assert status == 200",
            user_id=user_a_id
        )
        self.assertIsNotNone(tc_id, "Test case insertion failed.")

        # ==========================================
        # 3. VERIFY SECURITY ISOLATION FOR USER B
        # ==========================================

        # A. Verify User B gets no collections
        b_collections = self.db.get_all_collections(user_id=user_b_id)
        self.assertEqual(len(b_collections), 0, "Security Bug: User B can see User A's uploaded collections!")

        # B. Verify User B cannot fetch User A's collection by collection_id
        b_collection_lookup = self.db.get_collection(collection_id=col_id, user_id=user_b_id)
        self.assertIsNone(b_collection_lookup, "Security Bug: User B retrieved User A's specific collection details!")

        # C. Verify User B cannot access APIs belonging to User A's collection
        b_apis = self.db.get_apis_for_collection(collection_id=col_id, user_id=user_b_id)
        self.assertEqual(len(b_apis), 0, "Security Bug: User B retrieved API details under User A's collection!")

        # D. Verify User B cannot access scripts belonging to User A's API
        b_scripts = self.db.get_script_for_api(api_id=api_1_id, user_id=user_b_id)
        self.assertEqual(len(b_scripts), 0, "Security Bug: User B retrieved test scripts belonging to User A!")

        # E. Verify User B cannot access recommendations belonging to User A's API
        b_recs = self.db.get_recommendations_for_api(api_id=api_1_id, user_id=user_b_id)
        self.assertEqual(len(b_recs), 0, "Security Bug: User B retrieved recommendations belonging to User A!")

        # F. Verify User B cannot access test cases belonging to User A's API
        b_tcs = self.db.get_testcases_for_api(api_id=api_1_id, user_id=user_b_id)
        self.assertEqual(len(b_tcs), 0, "Security Bug: User B retrieved test cases belonging to User A!")

        # ==========================================
        # 4. CONFIRM INTACT RETRIEVAL FOR USER A
        # ==========================================

        # A. Verify User A can fetch their collection
        a_collections = self.db.get_all_collections(user_id=user_a_id)
        self.assertEqual(len(a_collections), 1)
        self.assertEqual(a_collections[0]["collection_name"], "Alpha Core Services")

        # B. Verify User A can lookup details
        a_collection_lookup = self.db.get_collection(collection_id=col_id, user_id=user_a_id)
        self.assertIsNotNone(a_collection_lookup)
        self.assertEqual(a_collection_lookup["file_name"], "alpha_api_collection.json")

        # C. Verify User A gets API details, scripts, recs, and test cases smoothly
        a_apis = self.db.get_apis_for_collection(collection_id=col_id, user_id=user_a_id)
        self.assertEqual(len(a_apis), 1)
        self.assertEqual(a_apis[0]["api_name"], "Get User Profile")

        a_scripts = self.db.get_script_for_api(api_id=api_1_id, user_id=user_a_id)
        self.assertEqual(len(a_scripts), 1)
        self.assertEqual(a_scripts[0]["script_name"], "test_get_user_profile.py")

        a_recs = self.db.get_recommendations_for_api(api_id=api_1_id, user_id=user_a_id)
        self.assertEqual(len(a_recs), 1)
        self.assertEqual(a_recs[0]["recommendation_type"], "Positive")

        a_tcs = self.db.get_testcases_for_api(api_id=api_1_id, user_id=user_a_id)
        self.assertEqual(len(a_tcs), 1)
        self.assertEqual(a_tcs[0]["testcase_type"], "Positive")

        print("\n[+] Verification SUCCESS: 100% Security Isolation Gated Successfully!")

if __name__ == "__main__":
    unittest.main()
