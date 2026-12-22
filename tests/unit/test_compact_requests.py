"""What Genie sends the model is trimmed without changing its meaning."""

from twiggy.agent.runtime import compact_schema, for_model


def test_schemas_lose_noise_but_keep_meaning() -> None:
    schema = {
        "type": "object",
        "title": "Search",
        "properties": {
            "query": {"type": "string", "default": "", "maxLength": 100, "description": "A dish."},
            "max_price": {
                "anyOf": [{"type": "integer", "exclusiveMinimum": 0}, {"type": "null"}],
                "default": None,
                "description": "Highest price.",
            },
            "veg_only": {"type": "boolean", "default": False},
            "limit": {"type": "integer", "default": 10, "maximum": 20},
        },
        "required": ["query"],
    }
    assert compact_schema(schema) == {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "A dish."},
            "max_price": {
                "type": "integer",
                "exclusiveMinimum": 0,
                "description": "Highest price.",
            },
            "veg_only": {"type": "boolean", "default": False},
            "limit": {"type": "integer", "default": 10, "maximum": 20},
        },
        "required": ["query"],
    }


def test_results_lose_fields_the_model_does_not_need_at_any_depth() -> None:
    result = {
        "restaurants": [
            {"id": "R1", "city": "Pune", "open_hours": "9-5", "is_open": True,
             "matching_dishes": [{"id": "D1", "jain_friendly": True, "allergens": ["soy"]}]},
        ],
        "applied_filters": {"query": "x"},
    }  # fmt: skip
    assert for_model(result) == {
        "restaurants": [
            {"id": "R1", "is_open": True, "matching_dishes": [{"id": "D1", "allergens": ["soy"]}]}
        ]
    }
