from __future__ import annotations
import sqlite3
import json
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, Any
from datetime import datetime

# --- Data Models (Encapsulation) ---

@dataclass
class Course:
    course_id: str
    course_name: str
    instructor: str
    enrollment_key: str

@dataclass
class Enrollment:
    user_id: str
    email: str
    course_id: str
    status: str
    enrolled_at: str
    course_name: Optional[str] = None
    instructor: Optional[str] = None
    enrollment_id: Optional[int] = None

# --- Custom Exceptions (Error Handling) ---

class EnrollmentError(Exception):
    """Base class for enrollment-related errors."""
    pass

class InvalidKeyError(EnrollmentError):
    """Raised when an enrollment key is incorrect or missing."""
    pass

# --- Repository Layer (Database Access) ---

class EnrollmentRepository:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def create_tables(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS courses (
                    course_id TEXT PRIMARY KEY,
                    course_name TEXT NOT NULL,
                    instructor TEXT NOT NULL,
                    enrollment_key TEXT NOT NULL UNIQUE
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS enrollments (
                    enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    email TEXT NOT NULL,
                    course_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    enrolled_at TEXT NOT NULL,
                    UNIQUE(user_id, course_id),
                    FOREIGN KEY(course_id) REFERENCES courses(course_id)
                )
            """)

    def save_course(self, course: Course):
        with self._connect() as conn:
            conn.execute("""
                INSERT OR IGNORE INTO courses (course_id, course_name, instructor, enrollment_key)
                VALUES (?, ?, ?, ?)
            """, (course.course_id, course.course_name, course.instructor, course.enrollment_key))

    def get_course_by_key(self, key: str) -> Optional[Course]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM courses WHERE enrollment_key = ?", (key,)).fetchone()
            return Course(**dict(row)) if row else None

    def get_enrollment(self, user_id: str, course_id: str) -> Optional[Enrollment]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM enrollments WHERE user_id = ? AND course_id = ?", 
                               (user_id, course_id)).fetchone()
            return Enrollment(**dict(row)) if row else None

    def upsert_enrollment(self, enrollment: Enrollment):
        # Business logic for timestamping moved to Service, but persistence happens here
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO enrollments (user_id, email, course_id, status, enrolled_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, course_id) DO UPDATE SET
                    status = excluded.status,
                    enrolled_at = excluded.enrolled_at
            """, (enrollment.user_id, enrollment.email, enrollment.course_id, 
                  enrollment.status, enrollment.enrolled_at))

    def get_student_history(self, user_id: str) -> list[Enrollment]:
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT e.*, c.course_name, c.instructor 
                FROM enrollments e 
                JOIN courses c ON e.course_id = c.course_id 
                WHERE e.user_id = ?
            """, (user_id,)).fetchall()
            return [Enrollment(**dict(row)) for row in rows]

# --- Service Layer (Business Meaning) ---

class EnrollmentService:
    STATUS_ENROLLED = "enrolled"
    STATUS_UNENROLLED = "unenrolled"

    def __init__(self, repository: EnrollmentRepository):
        self.repo = repository

    def enroll_with_key(self, user_id: str, email: str, key: str) -> Enrollment:
        # Validation moved out of SQL into Service
        if "@" not in email:
            raise EnrollmentError("Invalid email format.")

        course = self.repo.get_course_by_key(key.strip().upper())
        if not course:
            raise InvalidKeyError(f"Course key '{key}' not found.")

        new_enrollment = Enrollment(
            user_id=user_id,
            email=email,
            course_id=course.course_id,
            status=self.STATUS_ENROLLED,
            enrolled_at=datetime.now().isoformat()
        )
        
        self.repo.upsert_enrollment(new_enrollment)
        return self.repo.get_enrollment(user_id, course.course_id)

    def unenroll(self, user_id: str, course_id: str):
        record = self.repo.get_enrollment(user_id, course_id)
        if record:
            record.status = self.STATUS_UNENROLLED
            self.repo.upsert_enrollment(record)

    def get_summary(self, user_id: str) -> dict[str, int]:
        # Logic for summary counting centralized in Service
        history = self.repo.get_student_history(user_id)
        return {
            "total_records": len(history),
            "enrolled": sum(1 for e in history if e.status == self.STATUS_ENROLLED),
            "unenrolled": sum(1 for e in history if e.status == self.STATUS_UNENROLLED)
        }

# --- Entry Point ---

def main():
    db_path = Path("student_enrollment_refactored.db")
    repo = EnrollmentRepository(db_path)
    service = EnrollmentService(repo)

    repo.create_tables()
    
    # Seed data via repository
    sample_course = Course("MISY350", "Python for Business Analytics", "Dr. Rivera", "MISY350-SPRING")
    repo.save_course(sample_course)

    # Business operations via service
    try:
        print("Enrolling student...")
        enrollment = service.enroll_with_key("u100", "maya@example.edu", "MISY350-SPRING")
        print(f"Success: Enrolled in {enrollment.course_id}")
        
        print("\nStudent Summary:")
        print(service.get_summary("u100"))
        
    except EnrollmentError as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    main()