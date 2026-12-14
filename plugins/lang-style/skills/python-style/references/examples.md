# Python Style — Extended Examples

Fuller worked examples referenced from [SKILL.md](../SKILL.md) for rules that
benefit from a complete before/after or a larger realistic snippet.

## Modeling nested API data (Typing, rule 4)

```python
from dataclasses import dataclass
from typing import Any

@dataclass
class User:
    id: int
    user_name: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "User":
        return cls(id=data["id"], user_name=data["user_name"])

@dataclass
class BlogPost:
    id: int
    title: str
    content: str
    author: User | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BlogPost":
        author_data: dict[str, Any] | None = data.get("author")
        return cls(
            id=data["id"],
            title=data["title"],
            content=data["content"],
            author=User.from_dict(author_data) if author_data else None,
        )

def get_blog_post(post_id: int) -> BlogPost | None:
    raw_data: dict[str, Any] | None = fetch_post_from_api(post_id)
    if raw_data is None:
        return None
    return BlogPost.from_dict(raw_data)
```

Nested objects convert through their own `from_dict`, so the mapping from raw
JSON to typed fields lives entirely at the boundary.

## Guard clauses (Nesting & control flow, technique 1)

```python
# Wrong - the real work is nested under a condition.
def run_logic(input_str: str | None) -> bool:
    if input_str is not None:
        # complex logic here, possibly nested further - harder to read
        return results
    return False

# Correct - reject the bad case first; main logic stays at the top level.
def run_logic(input_str: str | None) -> bool:
    if input_str is None:
        return False
    # complex logic here - flatter and more readable
    return results
```

## Un-nesting chained conditions (Nesting & control flow, technique 2)

```python
# Wrong - each new condition adds a level of nesting.
def is_valid_date_string(input_str: str | None) -> bool:
    if input_str:
        regex_match: re.Match[str] | None = DATE_PATTERN.match(input_str)
        if regex_match:
            return is_valid_date(regex_match.group())
    return False

# Correct - short-circuit every check; the main logic never indents.
def is_valid_date_string(input_str: str | None) -> bool:
    if not input_str:
        return False
    regex_match: re.Match[str] | None = DATE_PATTERN.match(input_str)
    if not regex_match:
        return False
    return is_valid_date(regex_match.group())
```

## Graceful failure boundary (Exceptions, rule 3 exception)

```python
def handle_request(event: dict[str, Any]) -> Response:
    try:
        return process(event)     # the whole operation is the unit of failure
    except Exception as e:
        logger.exception("Unhandled error processing request: %s", e)
        return Response(status=500, body="Internal Server Error")
```

This is the one sanctioned place for a broad `except Exception` — a top-level
boundary that turns any unhandled error into a controlled response. It still
obeys rule 2: log before reacting.
