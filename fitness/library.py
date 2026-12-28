"""Starter data. Exercise names follow Hevy's style so a sync links them instead of duplicating."""

BODY_PARTS = [
    "Chest", "Back", "Shoulders", "Biceps", "Triceps", "Forearms", "Quads", "Hamstrings",
    "Glutes", "Hips", "Calves", "Core", "Full body", "Cardio", "Other",
]

EXERCISES = {
    "Chest": [
        "Bench Press (Barbell)", "Bench Press (Dumbbell)", "Bench Press (Smith Machine)",
        "Incline Bench Press (Barbell)", "Incline Bench Press (Dumbbell)", "Decline Bench Press (Barbell)",
        "Chest Press (Machine)", "Incline Chest Press (Machine)", "Chest Fly (Dumbbell)", "Chest Fly (Machine)",
        "Cable Fly Crossovers", "Low Cable Fly Crossovers", "Chest Dip", "Push Up", "Pullover (Dumbbell)",
    ],
    "Back": [
        "Deadlift (Barbell)", "Rack Pull", "Pull Up", "Chin Up", "Pull Up (Assisted)", "Lat Pulldown (Cable)",
        "Lat Pulldown - Close Grip (Cable)", "Straight Arm Lat Pulldown (Cable)", "Bent Over Row (Barbell)",
        "Dumbbell Row", "Pendlay Row (Barbell)", "T Bar Row", "Chest Supported Row (Dumbbell)",
        "Seated Cable Row - V Grip (Cable)", "Seated Row (Machine)", "Inverted Row", "Shrug (Barbell)",
        "Shrug (Dumbbell)", "Back Extension (Hyperextension)", "Good Morning (Barbell)",
    ],
    "Shoulders": [
        "Overhead Press (Barbell)", "Shoulder Press (Dumbbell)", "Shoulder Press (Machine)", "Arnold Press (Dumbbell)",
        "Push Press", "Lateral Raise (Dumbbell)", "Lateral Raise (Cable)", "Lateral Raise (Machine)",
        "Front Raise (Dumbbell)", "Rear Delt Reverse Fly (Dumbbell)", "Rear Delt Reverse Fly (Machine)", "Face Pull",
        "Upright Row (Barbell)",
    ],
    "Biceps": [
        "Bicep Curl (Barbell)", "Bicep Curl (Dumbbell)", "Bicep Curl (Cable)", "EZ Bar Biceps Curl",
        "Hammer Curl (Dumbbell)", "Hammer Curl (Cable)", "Preacher Curl (Barbell)", "Preacher Curl (Machine)",
        "Seated Incline Curl (Dumbbell)", "Concentration Curl", "Spider Curl (Dumbbell)",
    ],
    "Triceps": [
        "Triceps Pushdown", "Triceps Rope Pushdown", "Overhead Triceps Extension (Cable)",
        "Triceps Extension (Dumbbell)", "Skullcrusher (Barbell)", "Bench Press - Close Grip (Barbell)", "Triceps Dip",
        "Bench Dip", "Triceps Kickback (Dumbbell)", "Diamond Push Up",
    ],
    "Forearms": ["Seated Palms Up Wrist Curl", "Reverse Curl (Barbell)", "Farmers Walk", "Dead Hang", "Wrist Roller"],
    "Quads": [
        "Squat (Barbell)", "Front Squat", "Hack Squat (Machine)", "Squat (Smith Machine)", "Goblet Squat",
        "Leg Press (Machine)", "Leg Extension (Machine)", "Bulgarian Split Squat", "Lunge (Dumbbell)",
        "Walking Lunge (Dumbbell)", "Step Up", "Sissy Squat (Weighted)", "Wall Sit",
    ],
    "Hamstrings": [
        "Romanian Deadlift (Barbell)", "Romanian Deadlift (Dumbbell)", "Straight Leg Deadlift", "Lying Leg Curl (Machine)",
        "Seated Leg Curl (Machine)", "Nordic Hamstrings Curls", "Single Leg Romanian Deadlift (Dumbbell)",
    ],
    "Glutes": [
        "Hip Thrust (Barbell)", "Hip Thrust (Machine)", "Glute Bridge", "Sumo Deadlift", "Cable Pull Through",
        "Glute Kickback (Machine)", "Standing Cable Glute Kickbacks",
    ],
    "Hips": ["Hip Abduction (Machine)", "Hip Adduction (Machine)", "Lateral Band Walks", "Clamshell"],
    "Calves": [
        "Standing Calf Raise (Machine)", "Seated Calf Raise", "Calf Press (Machine)", "Standing Calf Raise (Dumbbell)",
        "Single Leg Standing Calf Raise",
    ],
    "Core": [
        "Plank", "Side Plank", "Crunch", "Cable Crunch", "Crunch (Machine)", "Hanging Leg Raise", "Hanging Knee Raise",
        "Lying Leg Raise", "Russian Twist (Weighted)", "Ab Wheel", "Dead Bug", "Cable Twist", "Decline Crunch",
    ],
    "Full body": [
        "Clean and Jerk (Barbell)", "Power Clean", "Snatch (Barbell)", "Thruster (Barbell)", "Kettlebell Swing",
        "Kettlebell Turkish Get Up", "Burpee", "Battle Ropes",
    ],
    "Cardio": [
        "Running", "Treadmill", "Walking", "Cycling", "Rowing Machine", "Elliptical Trainer", "Stair Machine",
        "Swimming", "Jump Rope", "Hiking", "HIIT",
    ],
}

TIMED = {"Plank", "Side Plank", "Dead Hang", "Wall Sit", "Farmers Walk", "Battle Ropes", *EXERCISES["Cardio"]}
ASSISTED = {"Pull Up (Assisted)"}


def kind(name: str) -> str:
    """'time' is logged as minutes and distance; for 'assisted' more weight means easier."""
    return "time" if name in TIMED else "assisted" if name in ASSISTED else "reps"


# Approximate generic values per 100 g; users can edit them on the Nutrition page.
FOODS = [
    ("Chicken breast, cooked", 165, 31, 0, 3.6, 0),
    ("Ground beef 90%, cooked", 217, 26, 0, 11.8, 0),
    ("Salmon, cooked", 206, 22, 0, 12.4, 0),
    ("Egg, whole", 143, 12.6, 0.7, 9.5, 0),
    ("Greek yogurt, nonfat", 59, 10.2, 3.6, 0.4, 0),
    ("Milk, whole", 61, 3.2, 4.8, 3.3, 0),
    ("White rice, cooked", 130, 2.7, 28.2, 0.3, 0.4),
    ("Oats, dry", 389, 16.9, 66.3, 6.9, 10.6),
    ("Sweet potato, baked", 90, 2, 20.7, 0.2, 3.3),
    ("Banana", 89, 1.1, 22.8, 0.3, 2.6),
    ("Broccoli", 34, 2.8, 6.6, 0.4, 2.6),
    ("Almonds", 579, 21.2, 21.6, 49.9, 12.5),
    ("Olive oil", 884, 0, 0, 100, 0),
]
