import sqlite3
import os
from datetime import datetime

class DBManager:
    """
    Database Manager for the Postman Collection -> Pytest Migrator.
    Handles connections and CRUD operations for SQLite.
    """

    def __init__(self, db_path=None):
        if db_path is None:
            # Fallback to default path relative to this file
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            self.db_path = os.getenv("DATABASE_PATH", os.path.join(base_dir, "database", "pytest_migrator.db"))
        else:
            self.db_path = db_path

        # Ensure directory exists
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)

        self.init_db()

    def get_connection(self):
        """Returns a sqlite3 connection with Row factory configured."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def init_db(self):
        """Initializes database schema if tables do not exist."""
        queries = [
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                onboarding_completed INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS uploaded_collections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                collection_name TEXT NOT NULL,
                file_name TEXT NOT NULL,
                uploaded_by TEXT NOT NULL,
                uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                total_apis INTEGER NOT NULL,
                status TEXT NOT NULL,
                score INTEGER DEFAULT 100,
                user_id INTEGER,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS api_details (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                collection_id INTEGER NOT NULL,
                api_name TEXT,
                method TEXT NOT NULL,
                endpoint TEXT NOT NULL,
                headers TEXT,
                request_body TEXT,
                query_params TEXT,
                user_id INTEGER,
                FOREIGN KEY (collection_id) REFERENCES uploaded_collections(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS generated_testcases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                api_id INTEGER NOT NULL,
                testcase_name TEXT NOT NULL,
                testcase_type TEXT NOT NULL,
                expected_result TEXT,
                generated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                user_id INTEGER,
                FOREIGN KEY (api_id) REFERENCES api_details(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS generated_scripts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                api_id INTEGER NOT NULL,
                script_name TEXT NOT NULL,
                script_content TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                user_id INTEGER,
                FOREIGN KEY (api_id) REFERENCES api_details(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS ai_recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                api_id INTEGER NOT NULL,
                recommendation TEXT NOT NULL,
                recommendation_type TEXT NOT NULL,
                generated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                user_id INTEGER,
                FOREIGN KEY (api_id) REFERENCES api_details(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        ]

        with self.get_connection() as conn:
            cursor = conn.cursor()
            for query in queries:
                cursor.execute(query)
            conn.commit()

        # Dynamic schema adjustment migration for onboarding_completed, role, is_disabled
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT onboarding_completed FROM users LIMIT 1;")
        except sqlite3.OperationalError:
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("ALTER TABLE users ADD COLUMN onboarding_completed INTEGER DEFAULT 0;")
                    conn.commit()
            except Exception:
                pass

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT role FROM users LIMIT 1;")
        except sqlite3.OperationalError:
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'user';")
                    conn.commit()
            except Exception:
                pass

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT is_disabled FROM users LIMIT 1;")
        except sqlite3.OperationalError:
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("ALTER TABLE users ADD COLUMN is_disabled INTEGER DEFAULT 0;")
                    conn.commit()
            except Exception:
                pass

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT reset_token FROM users LIMIT 1;")
        except sqlite3.OperationalError:
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("ALTER TABLE users ADD COLUMN reset_token TEXT DEFAULT NULL;")
                    conn.commit()
            except Exception:
                pass

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT reset_token_expiry FROM users LIMIT 1;")
        except sqlite3.OperationalError:
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("ALTER TABLE users ADD COLUMN reset_token_expiry DATETIME DEFAULT NULL;")
                    conn.commit()
            except Exception:
                pass

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT score FROM uploaded_collections LIMIT 1;")
        except sqlite3.OperationalError:
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("ALTER TABLE uploaded_collections ADD COLUMN score INTEGER DEFAULT 100;")
                    conn.commit()
            except Exception:
                pass

        # Dynamic schema migration to add user_id column to existing tables if missing
        tables_to_migrate = [
            "uploaded_collections",
            "api_details",
            "generated_testcases",
            "generated_scripts",
            "ai_recommendations"
        ]
        with self.get_connection() as conn:
            cursor = conn.cursor()
            for table in tables_to_migrate:
                try:
                    cursor.execute(f"PRAGMA table_info({table});")
                    columns = [row["name"] for row in cursor.fetchall()]
                    if "user_id" not in columns:
                        cursor.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE;")
                        conn.commit()
                except Exception as ex:
                    print(f"Migration error of schema column update on {table}: {ex}")

        # Seed default admin accounts
        self.seed_admin_accounts()

    def seed_admin_accounts(self):
        """Ensures that default admin accounts exist with role='admin' to allow direct admin workspace login."""
        admin_emails = ["admin@pytestmigrator.com", "admin@postmanmigrator.com"]
        default_pwd = "Admin@123"
        try:
            from werkzeug.security import generate_password_hash
            hashed = generate_password_hash(default_pwd)
            with self.get_connection() as conn:
                cursor = conn.cursor()
                for email in admin_emails:
                    cursor.execute("SELECT id FROM users WHERE email = ?;", (email.lower(),))
                    row = cursor.fetchone()
                    if row:
                        user_id = row[0]
                        cursor.execute(
                            "UPDATE users SET role = 'admin', is_disabled = 0 WHERE id = ?;",
                            (user_id,)
                        )
                    else:
                        cursor.execute(
                            "INSERT INTO users (full_name, email, password_hash, role, onboarding_completed, is_disabled) VALUES (?, ?, ?, ?, ?, ?);",
                            ("System Administrator", email.lower(), hashed, "admin", 1, 0)
                        )
                conn.commit()
        except Exception as e:
            print(f"Error seeding administrator accounts: {e}")

    # --- UPLOADED COLLECTIONS CRUD ---

    def insert_collection(self, collection_name, file_name, uploaded_by, total_apis, status="Pending", user_id=None, score=100):
        """Inserts a new collection upload and returns its ID."""
        sql = """
        INSERT INTO uploaded_collections (collection_name, file_name, uploaded_by, total_apis, status, user_id, score)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (collection_name, file_name, uploaded_by, total_apis, status, user_id, score))
            conn.commit()
            return cursor.lastrowid

    def update_collection_score(self, collection_id, score, user_id=None):
        """Updates the validation score rating of a collection."""
        if user_id is not None:
            sql = "UPDATE uploaded_collections SET score = ? WHERE id = ? AND user_id = ?;"
            params = (score, collection_id, user_id)
        else:
            sql = "UPDATE uploaded_collections SET score = ? WHERE id = ?;"
            params = (score, collection_id)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            conn.commit()

    def update_collection_status(self, collection_id, status, user_id=None):
        """Updates the processing status of a collection."""
        if user_id is not None:
            sql = "UPDATE uploaded_collections SET status = ? WHERE id = ? AND user_id = ?;"
            params = (status, collection_id, user_id)
        else:
            sql = "UPDATE uploaded_collections SET status = ? WHERE id = ?;"
            params = (status, collection_id)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            conn.commit()

    def get_collection(self, collection_id, user_id=None):
        """Fetches details of a specific collection with optional data isolation check."""
        if user_id is not None:
            sql = "SELECT * FROM uploaded_collections WHERE id = ? AND user_id = ?;"
            params = (collection_id, user_id)
        else:
            sql = "SELECT * FROM uploaded_collections WHERE id = ?;"
            params = (collection_id,)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            row = cursor.fetchone()
            return dict(row) if row else None

    def delete_collection(self, collection_id, user_id=None):
        """Deletes a collection and cascades to its API details and test artifacts."""
        if user_id is not None:
            sql = "DELETE FROM uploaded_collections WHERE id = ? AND user_id = ?;"
            params = (collection_id, user_id)
        else:
            sql = "DELETE FROM uploaded_collections WHERE id = ?;"
            params = (collection_id,)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            conn.commit()
            return cursor.rowcount > 0

    def get_all_collections(self, user_id=None):
        """Fetches all uploaded collections isolated by user session if provided."""
        if user_id is not None:
            sql = "SELECT * FROM uploaded_collections WHERE user_id = ? ORDER BY uploaded_at DESC;"
            params = (user_id,)
        else:
            sql = "SELECT * FROM uploaded_collections ORDER BY uploaded_at DESC;"
            params = ()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    # --- API DETAILS CRUD ---

    def insert_api_details(self, collection_id, api_name, method, endpoint, headers=None, request_body=None, query_params=None, user_id=None):
        """Inserts extracted API endpoint details and returns its ID."""
        sql = """
        INSERT INTO api_details (collection_id, api_name, method, endpoint, headers, request_body, query_params, user_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (collection_id, api_name, method, endpoint, headers, request_body, query_params, user_id))
            conn.commit()
            return cursor.lastrowid

    def get_apis_for_collection(self, collection_id, user_id=None):
        """Fetches all APIs associated with a collection."""
        if user_id is not None:
            sql = "SELECT * FROM api_details WHERE collection_id = ? AND user_id = ?;"
            params = (collection_id, user_id)
        else:
            sql = "SELECT * FROM api_details WHERE collection_id = ?;"
            params = (collection_id,)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    # --- GENERATED TESTCASES CRUD ---

    def insert_testcase(self, api_id, testcase_name, testcase_type, expected_result, user_id=None):
        """Inserts a generated test case."""
        sql = """
        INSERT INTO generated_testcases (api_id, testcase_name, testcase_type, expected_result, user_id)
        VALUES (?, ?, ?, ?, ?);
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (api_id, testcase_name, testcase_type, expected_result, user_id))
            conn.commit()
            return cursor.lastrowid

    def get_testcases_for_api(self, api_id, user_id=None):
        """Fetches all test cases for a specific API."""
        if user_id is not None:
            sql = "SELECT * FROM generated_testcases WHERE api_id = ? AND user_id = ?;"
            params = (api_id, user_id)
        else:
            sql = "SELECT * FROM generated_testcases WHERE api_id = ?;"
            params = (api_id,)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    # --- GENERATED SCRIPTS CRUD ---

    def insert_script(self, api_id, script_name, script_content, user_id=None):
        """Inserts generated pytest script details."""
        sql = """
        INSERT INTO generated_scripts (api_id, script_name, script_content, user_id)
        VALUES (?, ?, ?, ?);
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (api_id, script_name, script_content, user_id))
            conn.commit()
            return cursor.lastrowid

    def get_script_for_api(self, api_id, user_id=None):
        """Fetches generated scripts for a specific API."""
        if user_id is not None:
            sql = "SELECT * FROM generated_scripts WHERE api_id = ? AND user_id = ?;"
            params = (api_id, user_id)
        else:
            sql = "SELECT * FROM generated_scripts WHERE api_id = ?;"
            params = (api_id,)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    # --- AI RECOMMENDATIONS CRUD ---

    def insert_recommendation(self, api_id, recommendation, recommendation_type, user_id=None):
        """Inserts an AI recommendation."""
        sql = """
        INSERT INTO ai_recommendations (api_id, recommendation, recommendation_type, user_id)
        VALUES (?, ?, ?, ?);
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (api_id, recommendation, recommendation_type, user_id))
            conn.commit()
            return cursor.lastrowid

    def get_recommendations_for_api(self, api_id, user_id=None):
        """Fetches AI recommendations for a specific API."""
        if user_id is not None:
            sql = "SELECT * FROM ai_recommendations WHERE api_id = ? AND user_id = ?;"
            params = (api_id, user_id)
        else:
            sql = "SELECT * FROM ai_recommendations WHERE api_id = ?;"
            params = (api_id,)
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    # --- USER AUTH LOGISTICS ---

    def insert_user(self, full_name, email, password_hash):
        """Creates a new user account profile in safety."""
        sql = """
        INSERT INTO users (full_name, email, password_hash)
        VALUES (?, ?, ?);
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(sql, (full_name, email, password_hash))
                conn.commit()
                return cursor.lastrowid
        except sqlite3.IntegrityError:
            # Email address violation constraint
            return None

    def get_user_by_email(self, email):
        """Looks up a user profile by their email handle."""
        sql = "SELECT * FROM users WHERE email = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (email,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id):
        """Looks up a user profile by their user ID."""
        sql = "SELECT * FROM users WHERE id = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (user_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_user_onboarding_completed(self, user_id, completed=1):
        """Updates the onboarding completion flag for a user."""
        sql = "UPDATE users SET onboarding_completed = ? WHERE id = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (completed, user_id))
            conn.commit()

    # --- ADMIN CONTROL BOARD OPERATIONS ---

    def get_admin_stats(self):
        """Fetches aggregate administrator statistics."""
        stats = {
            "total_users": 0,
            "total_collections": 0,
            "total_scripts": 0,
            "total_testcases": 0,
            "success_rate": 100
        }
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT COUNT(*) FROM users;")
            stats["total_users"] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM uploaded_collections;")
            stats["total_collections"] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM generated_scripts;")
            stats["total_scripts"] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM generated_testcases;")
            stats["total_testcases"] = cursor.fetchone()[0]
            
            # success rate
            cursor.execute("SELECT COUNT(*) FROM uploaded_collections WHERE status = 'Completed';")
            completed = cursor.fetchone()[0]
            if stats["total_collections"] > 0:
                stats["success_rate"] = round((completed / stats["total_collections"]) * 100)
            
        return stats

    def get_all_users_admin(self, search_query=None):
        """Retrieves user profiles for admin panel control."""
        if search_query:
            sql = "SELECT id, full_name, email, role, is_disabled FROM users WHERE email LIKE ? ORDER BY id DESC;"
            params = (f"%{search_query}%",)
        else:
            sql = "SELECT id, full_name, email, role, is_disabled FROM users ORDER BY id DESC;"
            params = ()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [row if isinstance(row, dict) else dict(row) for row in cursor.fetchall()]

    def get_all_collections_admin(self):
        """Fetches all collections with owner information."""
        sql = """
        SELECT c.*, u.full_name as owner_name, u.email as owner_email 
        FROM uploaded_collections c 
        LEFT JOIN users u ON c.user_id = u.id 
        ORDER BY c.id DESC;
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql)
            return [row if isinstance(row, dict) else dict(row) for row in cursor.fetchall()]

    def update_user_disabled_status(self, user_id, is_disabled_val):
        """Enables/Disables a user account."""
        sql = "UPDATE users SET is_disabled = ? WHERE id = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (is_disabled_val, user_id))
            conn.commit()

    def update_user_role(self, user_id, new_role):
        """Changes user account role."""
        sql = "UPDATE users SET role = ? WHERE id = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (new_role, user_id))
            conn.commit()

    def delete_user_admin(self, user_id):
        """Purges a user account and triggers cascade delete."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM users WHERE id = ?;", (user_id,))
            conn.commit()

    def set_user_reset_token(self, email, token, expiry_str):
        """Prepares reset token and expiry timestamp for the specified user email."""
        sql = "UPDATE users SET reset_token = ?, reset_token_expiry = ? WHERE email = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (token, expiry_str, email.lower()))
            conn.commit()
            return cursor.rowcount > 0

    def get_user_by_reset_token(self, token):
        """Looks up a user profile by current reset token."""
        sql = "SELECT * FROM users WHERE reset_token = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (token,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_user_password(self, user_id, password_hash):
        """Updates the password hash and invalidates any active reset tokens."""
        sql = "UPDATE users SET password_hash = ?, reset_token = NULL, reset_token_expiry = NULL WHERE id = ?;"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (password_hash, user_id))
            conn.commit()


