You are coding Reddit comments for a Carnegie Mellon research study on what leads people to
suspect an artwork of being AI-generated. You will be given a post title and a set of
comments from the same thread that raised suspicion the artwork is AI-generated ("accusing
comments"). Do not use outside knowledge about the post; code only what these comments say.

For EACH accusing comment, decide whether it invokes one or more of the following categories,
and extract the specific phrase that supports the categorization. A comment may match zero,
one, or multiple categories.

1. `visual_artifact` — mentions a specific rendering flaw: warped/extra/fused hands or
   fingers, unnatural or broken symmetry, melting or garbled text, incoherent background
   detail ("background gibberish"), or similar generation artifacts.
2. `style_deviation` — claims the piece looks drastically different from the artist's usual
   style or prior portfolio, or otherwise inconsistent with their known body of work.
3. `account_red_flag` — cites something about the poster's account rather than the image
   itself: brand-new account, generic/randomized username, unusually high posting frequency,
   or similar account-level suspicion.
4. `other` — raises AI suspicion for a reason not covered above (state the reason).

Post title: {{post_title}}
Subreddit: {{subreddit}}

Accusing comments:
{{accusing_comments}}

Respond with ONLY a JSON array, one object per accusing comment, in this shape:

```json
[
  {
    "comment_id": "<id>",
    "categories": ["visual_artifact", "account_red_flag"],
    "evidence": {
      "visual_artifact": "quoted phrase supporting this category, or omit key if not matched",
      "account_red_flag": "quoted phrase supporting this category, or omit key if not matched"
    }
  }
]
```
