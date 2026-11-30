from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING


PROFILE_SETUP_QUESTION_DEFINITIONS: list[dict[str, Any]] = [
    {
        "key": "role",
        "prompt": "What describes you best?",
        "type": "mcq",
        "options": [
            {"id": "student", "label": "Student"},
            {"id": "engineer", "label": "Engineer"},
            {"id": "researcher", "label": "Researcher"},
            {"id": "founder", "label": "Founder"},
            {"id": "writer_creator", "label": "Writer / creator"},
            {"id": "other", "label": "Something else"},
        ],
        "required": True,
        "order": 1,
        "version": 1,
        "active": True,
    },
    {
        "key": "experience_level",
        "prompt": "How would you describe your experience level?",
        "type": "mcq",
        "options": [
            {"id": "beginner", "label": "Beginner"},
            {"id": "intermediate", "label": "Intermediate"},
            {"id": "advanced", "label": "Advanced"},
            {"id": "expert", "label": "Expert"},
        ],
        "required": True,
        "order": 2,
        "version": 1,
        "active": True,
    },
    {
        "key": "work_style",
        "prompt": "How do you like to work?",
        "type": "mcq",
        "options": [
            {"id": "deep_focus", "label": "Deep focus"},
            {"id": "fast_exploration", "label": "Fast exploration"},
            {"id": "team_collaboration", "label": "Team collaboration"},
            {"id": "study_sprints", "label": "Study in sprints"},
            {"id": "mix", "label": "A mix of everything"},
        ],
        "required": True,
        "order": 3,
        "version": 1,
        "active": True,
    },
    {
        "key": "primary_goal",
        "prompt": "What would you like to do first?",
        "type": "mcq",
        "options": [
            {"id": "understand_research", "label": "Understand research"},
            {"id": "study_smarter", "label": "Study smarter"},
            {"id": "ship_a_project", "label": "Ship a project"},
            {"id": "organize_knowledge", "label": "Organize my knowledge"},
            {"id": "explore", "label": "Explore what is possible"},
        ],
        "required": True,
        "order": 4,
        "version": 1,
        "active": True,
    },
    {
        "key": "preferred_answer_style",
        "prompt": "How should উপলব্ধি usually explain things?",
        "type": "mcq",
        "options": [
            {"id": "concise_direct", "label": "Concise and direct"},
            {"id": "clear_thoughtful", "label": "Clear and thoughtful"},
            {"id": "detailed_teaching", "label": "Detailed and teaching-oriented"},
            {"id": "academic_precise", "label": "Academic and precise"},
        ],
        "required": True,
        "order": 5,
        "version": 1,
        "active": True,
    },
]


async def create_profile_setup_questions(database) -> None:
    """Create or refresh the static onboarding question definitions."""

    collection = database["profile_setup_questions"]

    await collection.create_index(
        [("key", ASCENDING)],
        unique=True,
    )

    now = datetime.now(timezone.utc)

    for question in PROFILE_SETUP_QUESTION_DEFINITIONS:
        await collection.update_one(
            {"key": question["key"]},
            {
                "$set": {
                    **question,
                    "updated_at": now,
                },
                "$setOnInsert": {
                    "created_at": now,
                },
            },
            upsert=True,
        )
