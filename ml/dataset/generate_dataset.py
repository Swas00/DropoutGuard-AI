"""
DropoutGuard AI - Simulated demo cohort generator.

Generates 1,250 SIMULATED students for the demo. These are not real students and
carry no outcome labels. Each student gets one hidden "struggle" level that moves
all of their indicators together (attendance, grades, assignments, backlogs, ...),
plus noise, so the cohort has a continuous spread instead of hand-sized buckets.

88% of students are drawn from a mostly-healthy population and 12% from a
struggling subgroup. The risk spread shown on the dashboard is whatever the
trained model scores for these students; it is not a finding about real students.
The model itself is trained and evaluated on the real UCI dataset (see train.py).

Demo anchor STU1024 (Kavya Sharma) is a fixed example profile that the model
rates HIGH risk on its own (no score override anywhere in the app).
"""

import os
import numpy as np
import pandas as pd

SEED = 42
N_STUDENTS = 1250
STRUGGLING_SHARE = 0.12

COURSES = ["B.Tech Computer Science", "MCA", "BCA", "B.Tech Electronics", "MBA", "B.Tech Mechanical"]
FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan",
    "Shaurya", "Atharva", "Dhruv", "Kabir", "Rohan", "Ananya", "Diya", "Saanvi", "Aadhya", "Pari",
    "Fatima", "Isha", "Navya", "Riya", "Myra", "Meera", "Pooja", "Sneha", "Tanvi", "Zoya",
    "Rahul", "Kavya", "Deepak", "Vikram", "Neha", "Priya", "Amit", "Manish", "Shreya", "Simran"
]
LAST_NAMES = [
    "Sharma", "Verma", "Patel", "Mehta", "Singh", "Kumar", "Iyer", "Nair", "Reddy", "Rao",
    "Gupta", "Das", "Joshi", "Bose", "Chatterjee", "Mishra", "Malhotra", "Kapoor", "Chopra", "Kulkarni"
]


def draw_features(rng, n, a, b):
    s = rng.beta(a, b, n)  # hidden struggle level in [0, 1]
    attendance = np.clip(92 - 48 * s + rng.normal(0, 4, n), 30, 99).round()
    previous_gpa = np.clip(8.3 - 1.6 * s + rng.normal(0, 0.45, n), 4.5, 9.8).round(2)
    shift = 0.2 - 1.5 * s + rng.normal(0, 0.25, n)
    current_gpa = np.clip(previous_gpa + shift, 3.5, 10).round(2)
    assignment_rate = np.clip(95 - 60 * s + rng.normal(0, 6, n), 15, 100).round()
    internal_marks = np.clip(88 - 38 * s + rng.normal(0, 6, n), 30, 99).round()
    backlogs = np.minimum(rng.poisson(0.25 + 4.5 * s ** 1.3), 6)
    engagement = np.clip(88 - 48 * s + rng.normal(0, 7, n), 20, 98).round()
    return pd.DataFrame({
        "attendance": attendance.astype(int),
        "previous_gpa": previous_gpa,
        "current_gpa": current_gpa,
        "assignment_rate": assignment_rate.astype(int),
        "internal_marks": internal_marks.astype(int),
        "backlogs": backlogs.astype(int),
        "engagement": engagement.astype(int),
    })


def generate_students(n=N_STUDENTS):
    rng = np.random.default_rng(SEED)
    n_struggling = int(round(n * STRUGGLING_SHARE))
    df = pd.concat([
        draw_features(rng, n - n_struggling, 1.3, 4.5),
        draw_features(rng, n_struggling, 4.0, 2.5),
    ], ignore_index=True)
    df = df.sample(frac=1, random_state=SEED).reset_index(drop=True)

    df.insert(0, "student_id", [f"STU{i:04d}" for i in range(1, n + 1)])
    df.insert(1, "name", [f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}" for _ in range(n)])
    df.insert(2, "course", rng.choice(COURSES, n))
    df.insert(3, "semester", rng.integers(1, 9, n))

    # Fixed demo anchor. A struggling-student example the model rates HIGH on its own.
    idx = df.index[df["student_id"] == "STU1024"][0]
    df.loc[idx, ["name", "course", "semester"]] = ["Kavya Sharma", "MCA", 3]
    df.loc[idx, ["attendance", "previous_gpa", "current_gpa", "assignment_rate",
                 "internal_marks", "backlogs", "engagement"]] = [52, 7.1, 5.6, 40, 58, 3, 45]

    df["gpa_trend"] = (df["current_gpa"] - df["previous_gpa"]).round(2)

    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "students_dataset.csv")
    df.to_csv(output_path, index=False)
    print(f"Generated simulated cohort with {len(df)} rows saved to: {output_path}")
    return df


if __name__ == "__main__":
    generate_students()
