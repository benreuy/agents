# Agents Course — Technique Notes

Personal reference built lesson by lesson. Each section names the technique, explains the idea, and shows the key patterns from the labs.

---

## Lesson 3 — Lab 3: Structured Output & Evaluator Pattern

**Source:** `1_foundations/3_lab3.ipynb`  
**Week 1, Day 4**

### What this lab built

A personal website chatbot (Gradio UI) that answers as you, using LinkedIn PDF + `summary.txt` in the system prompt. Then the lab adds **quality control**: a second LLM judges every answer before the user sees it, using **structured output** so Python gets typed fields back.

Three goals (no agent framework):

1. Ask an LLM to **evaluate** an answer  
2. **Rerun** if evaluation fails  
3. Wire both into one **`chat()`** workflow  

---

### Technique 1: Structured Output

**Name:** Structured Output (also called *JSON schema* / *typed LLM response*)

**Problem:** Normal `chat.completions.create()` returns **free text**. Your code cannot safely do `if result.is_acceptable` on a string.

**Solution:** Define a **schema** (Pydantic model), pass it as `response_format`, call **`.parse()`** instead of `.create()`. The API returns JSON that matches the schema; the SDK validates it and gives you a Python object.

#### Step A — Define the schema with Pydantic

```python
from pydantic import BaseModel

class Evaluation(BaseModel):
    is_acceptable: bool   # True / False verdict
    feedback: str         # Why it passed or failed
```

| Concept | Python (this lab) | TypeScript analogy |
|---------|-------------------|-------------------|
| Shape only | `TypedDict` / hints | `interface` |
| Shape + runtime validation | **Pydantic `BaseModel`** | **Zod** |

Pydantic is **not** just an interface: it validates and parses at **runtime** when the model responds.

#### Step B — Call the API with structured output

```python
def evaluate(reply, message, history) -> Evaluation:
    messages = [
        {"role": "system", "content": evaluator_system_prompt},
        {"role": "user", "content": evaluator_user_prompt(reply, message, history)},
    ]
    response = gemini.beta.chat.completions.parse(
        model="gemini-2.5-flash",
        messages=messages,
        response_format=Evaluation,   # <-- schema goes here
    )
    return response.choices[0].message.parsed   # <-- Evaluation instance
```

| Piece | Meaning |
|-------|---------|
| `.parse(...)` | Structured-output endpoint (not plain `.create()`) |
| `response_format=Evaluation` | "Return JSON matching this Pydantic class" |
| `.parsed` | Already validated `Evaluation` object (not a string) |

After this you can write:

```python
if evaluation.is_acceptable:
    ...
else:
    print(evaluation.feedback)
```

#### Gemini via OpenAI-compatible client

```python
gemini = OpenAI(
    api_key=os.getenv("GOOGLE_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
)
```

Same `OpenAI` SDK, different `base_url` and key. Evaluator uses Gemini; generator still uses OpenAI GPT-4o-mini.

---

### Technique 2: Evaluator pattern

**Name:** Evaluator pattern (generator + judge)

Two LLMs, two jobs:

| Role | Model | Function |
|------|-------|----------|
| **Generator** | `gpt-4o-mini` | Answers the user (`chat`, `rerun`) |
| **Evaluator** | `gemini-2.5-flash` | Judges the answer (`evaluate`) |

Using a **different** model as judge reduces the generator "grading its own homework."

#### Evaluator prompts (regular names, not Python keywords)

- `evaluator_system_prompt` — who the judge is, what "acceptable" means, your summary + LinkedIn context  
- `evaluator_user_prompt(reply, message, history)` — **function** that builds the user message: conversation + latest question + latest reply  

```python
def evaluator_user_prompt(reply, message, history):
    user_prompt = f"Here's the conversation...\n\n{history}\n\n"
    user_prompt += f"Latest message from User:\n\n{message}\n\n"
    user_prompt += f"Latest response from Agent:\n\n{reply}\n\n"
    user_prompt += "Please evaluate..."
    return user_prompt
```

These are **variables/functions you named** — not reserved words like `def` or `return`.

---

### Technique 3: Retry with feedback (`rerun`)

**Name:** Retry with feedback / self-correction loop

When `evaluation.is_acceptable` is `False`, `chat()` calls `rerun()` once:

```python
def rerun(reply, message, history, feedback):
    updated_system_prompt = system_prompt + """
## Previous answer rejected
...
## Your attempted answer:
""" + reply + """
## Reason for rejection:
""" + feedback

    messages = [{"role": "system", "content": updated_system_prompt}] + history + [{"role": "user", "content": message}]
    response = openai.chat.completions.create(model="gpt-4o-mini", messages=messages)
    return response.choices[0].message.content
```

The model sees **what it said** and **why it was rejected**, then tries again. This lab only retries **once** (no loop).

---

### Full `chat()` workflow

```python
def chat(message, history):
    # 1) Pick system prompt (demo sabotage if "patent" in message)
    if "patent" in message:
        system = system_prompt + "... respond only in pig latin ..."
    else:
        system = system_prompt

    # 2) First answer (generator)
    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": message}]
    reply = openai.chat.completions.create(...).choices[0].message.content

    # 3) Judge (structured output)
    evaluation = evaluate(reply, message, history)

    # 4) Pass or rerun
    if evaluation.is_acceptable:
        return reply
    else:
        reply = rerun(reply, message, history, evaluation.feedback)
        return reply
```

#### What causes `rerun`? (pig latin demo)

| Step | What happens |
|------|----------------|
| User asks about **patent** | `if "patent" in message` adds pig-latin instruction to system prompt |
| GPT first reply | Answers in pig latin (bad on purpose) |
| `evaluate()` | Gemini returns `is_acceptable=False` + `feedback` via **structured output** |
| `rerun()` | GPT gets normal prompt + failed answer + feedback → normal English reply |

**Pig latin** → bad first answer. **Evaluator `False`** → `rerun` runs.

For normal questions (no `"patent"`), the first answer usually passes and `rerun` never runs.

---

### Messages list pattern (OpenAI chat format)

Every API call sends a **list of dicts**:

```python
messages = [
    {"role": "system", "content": "..."},      # instructions
    {"role": "user", "content": "..."},        # human
    {"role": "assistant", "content": "..."},   # prior bot replies (in history)
]
```

`history` from Gradio is pasted in the middle so the model remembers the conversation.

---

### Flow diagram

```
User message
    |
    v
[Generator: GPT-4o-mini] ---> reply (text)
    |
    v
[Evaluator: Gemini + Structured Output] ---> Evaluation { is_acceptable, feedback }
    |
    +-- is_acceptable == True  ---> return reply
    |
    +-- is_acceptable == False ---> [rerun: GPT + feedback] ---> return new reply
```

---

### Key takeaways

1. **Structured output** = Pydantic model + `response_format` + `.parse()` + `.parsed`  
2. Use it when your code needs **fields**, not paragraphs (`bool`, `str`, enums, lists)  
3. **Evaluator pattern** = separate model checks quality before the user sees the answer  
4. **`rerun`** = one retry with rejection reason in the system prompt  
5. `.create()` = free text | `.parse()` = typed object  
6. After changing `.env` keys: `load_dotenv(override=True)` and re-run the `gemini = OpenAI(...)` cell (or restart kernel)

---

<!-- Append new lessons below this line -->
