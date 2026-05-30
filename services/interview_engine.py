"""
Interview Engine for ResumeIQ.

Generates personalised interview preparation material from resume + JD data:
  • Technical questions per skill
  • HR / behavioral questions
  • Project viva deep-dives
  • MCQ + scenario mock tests (easy / medium / hard)
  • Day-by-day study plans (7 / 15 / 30 days)
  • Interview readiness score
  • Recruiter simulation
  • Coding questions by role

Public API:
    engine = InterviewEngine(resume_data, jd_data, analysis_data)
    full   = engine.generate_all()
    # or call individual generators
    qs     = engine.generate_technical_questions()
    plan   = engine.generate_study_plan(days=30)
"""

import math
import logging
from typing import Optional

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Technical question bank  (key = lowercase skill name)
# ─────────────────────────────────────────────────────────────────────────────
_TECH_QUESTIONS: dict[str, list[dict]] = {

    "python": [
        {"question": "What is the difference between `is` and `==` in Python, and when should each be used?",
         "difficulty": "easy", "topic": "Python Fundamentals",
         "hint": "is checks identity (same object); == checks equality (same value).",
         "follow_up": "What are the implications for mutable vs. immutable types?"},
        {"question": "Explain Python's GIL (Global Interpreter Lock) and its impact on multi-threaded programs.",
         "difficulty": "medium", "topic": "Python Concurrency",
         "hint": "Consider when threading still helps (I/O-bound) vs. multiprocessing (CPU-bound).",
         "follow_up": "How do you achieve true parallelism in Python?"},
        {"question": "What are Python decorators? Write one that measures function execution time.",
         "difficulty": "medium", "topic": "Python Advanced",
         "hint": "Use functools.wraps to preserve the wrapped function's metadata.",
         "follow_up": "Can decorators accept arguments? Show an example."},
        {"question": "Explain the difference between generators and list comprehensions. When do you prefer a generator?",
         "difficulty": "medium", "topic": "Python Iterators",
         "hint": "Generators are lazy — they yield one item at a time, saving memory.",
         "follow_up": "What is `yield from` used for?"},
        {"question": "What are Python's dunder methods? Implement a custom context manager using __enter__ and __exit__.",
         "difficulty": "medium", "topic": "Python OOP",
         "hint": "Context managers implement the protocol used by `with` statements.",
         "follow_up": "Implement a retry context manager that retries on exception."},
        {"question": "How does Python's memory management work? Explain reference counting and cyclic GC.",
         "difficulty": "hard", "topic": "Python Internals",
         "hint": "Reference cycles (A → B → A) aren't caught by refcounting alone.",
         "follow_up": "How would you detect a memory leak in a long-running Python service?"},
        {"question": "Explain metaclasses. When would you use one over a class decorator?",
         "difficulty": "hard", "topic": "Python Metaprogramming",
         "hint": "`type` is the default metaclass; it intercepts class creation.",
         "follow_up": "How does Django's ORM use metaclasses?"},
    ],

    "javascript": [
        {"question": "Explain the event loop, call stack, and the difference between microtasks and macrotasks.",
         "difficulty": "medium", "topic": "JavaScript Runtime",
         "hint": "Promises use the microtask queue, which drains before the next macrotask.",
         "follow_up": "What is the output order of `setTimeout(fn,0)` vs. `Promise.resolve().then(fn)`?"},
        {"question": "What is a closure in JavaScript? Provide a practical use case.",
         "difficulty": "medium", "topic": "JavaScript Fundamentals",
         "hint": "Closures capture the surrounding lexical scope at the time of function creation.",
         "follow_up": "Explain the classic IIFE pattern and why it was widely used."},
        {"question": "Explain prototypal inheritance. How does the prototype chain work?",
         "difficulty": "medium", "topic": "JavaScript OOP",
         "hint": "Every object has a [[Prototype]] reference; property lookup walks the chain.",
         "follow_up": "How does ES6 `class` syntax relate to prototypes underneath?"},
        {"question": "What are async/await and Promises? Walk through error handling patterns for each.",
         "difficulty": "medium", "topic": "Async JavaScript",
         "hint": "async/await is syntactic sugar over Promises; always handle rejections.",
         "follow_up": "How would you run 5 promises in parallel and wait for all to settle?"},
        {"question": "Explain `this` binding across arrow functions, regular functions, and class methods.",
         "difficulty": "medium", "topic": "JavaScript this",
         "hint": "Arrow functions inherit `this` lexically; regular functions bind at call site.",
         "follow_up": "What do `call`, `apply`, and `bind` do differently?"},
    ],

    "typescript": [
        {"question": "What are TypeScript generics? Provide a real-world example with constraints.",
         "difficulty": "medium", "topic": "TypeScript Generics",
         "hint": "Generic constraints use `extends` to restrict the type parameter.",
         "follow_up": "What is `infer` used for in conditional types?"},
        {"question": "What is the difference between `interface` and `type` in TypeScript?",
         "difficulty": "easy", "topic": "TypeScript Types",
         "hint": "Interfaces support declaration merging; types support union/intersection.",
         "follow_up": "When would you choose one over the other in a large codebase?"},
        {"question": "Explain TypeScript utility types: Partial, Required, Pick, Omit, Record, and ReturnType.",
         "difficulty": "medium", "topic": "TypeScript Utility Types",
         "hint": "These are built-in mapped types — study how they're implemented in lib.d.ts.",
         "follow_up": "Implement a custom `DeepReadonly<T>` utility type."},
        {"question": "How does TypeScript's structural typing work?",
         "difficulty": "medium", "topic": "TypeScript Type System",
         "hint": "TS checks shape (duck typing), not nominal identity.",
         "follow_up": "What is `unknown` and how is it safer than `any`?"},
    ],

    "java": [
        {"question": "Explain the JVM, JDK, and JRE. What happens when Java code is compiled and executed?",
         "difficulty": "easy", "topic": "Java Platform",
         "hint": "Bytecode runs on the JVM; JIT compiles hot paths to native code.",
         "follow_up": "What are the differences between the major JVM implementations?"},
        {"question": "Explain Java concurrency — Thread, Runnable, ExecutorService, and synchronization primitives.",
         "difficulty": "hard", "topic": "Java Concurrency",
         "hint": "Prefer ExecutorService; use synchronized/Lock for shared mutable state.",
         "follow_up": "When is `volatile` necessary, and what guarantees does it provide?"},
        {"question": "What are Java generics and type erasure? What are their runtime limitations?",
         "difficulty": "medium", "topic": "Java Generics",
         "hint": "Generic type information is erased at runtime — you cannot do `new T()`.",
         "follow_up": "How do bounded wildcards (`? extends` and `? super`) work?"},
        {"question": "Explain the Java Streams API. Find the top 5 highest-paid employees from a list.",
         "difficulty": "medium", "topic": "Java Streams",
         "hint": "stream().sorted(Comparator.reverseOrder()).limit(5).collect()",
         "follow_up": "What is the difference between `map` and `flatMap`?"},
    ],

    "react": [
        {"question": "Explain React's reconciliation algorithm and virtual DOM diffing.",
         "difficulty": "medium", "topic": "React Internals",
         "hint": "React compares element type + key to decide reuse vs. unmount.",
         "follow_up": "How do React keys affect reconciliation, and what is the danger of using array indices?"},
        {"question": "What are React hooks? Explain useState, useEffect, useCallback, and useMemo.",
         "difficulty": "medium", "topic": "React Hooks",
         "hint": "Hooks let functional components use state and lifecycle without classes.",
         "follow_up": "When would you use useCallback vs. useMemo?"},
        {"question": "How does React Context API work? When would you use it over a state library?",
         "difficulty": "medium", "topic": "React State Management",
         "hint": "Context avoids prop drilling but re-renders all consumers on value change.",
         "follow_up": "What are the performance implications, and how do you mitigate them?"},
        {"question": "Explain React rendering optimisation — React.memo, useMemo, useCallback, and code splitting.",
         "difficulty": "hard", "topic": "React Performance",
         "hint": "Memoisation prevents re-renders when props/values haven't changed.",
         "follow_up": "How does React Suspense work with lazy loading and data fetching?"},
    ],

    "node.js": [
        {"question": "Explain the Node.js event loop — its phases, process.nextTick, and setImmediate.",
         "difficulty": "hard", "topic": "Node.js Runtime",
         "hint": "6 phases: timers → pending callbacks → idle → poll → check → close callbacks.",
         "follow_up": "What happens to your users when the event loop is blocked by a CPU-heavy task?"},
        {"question": "How does Node.js handle high concurrency without multiple threads?",
         "difficulty": "medium", "topic": "Node.js Architecture",
         "hint": "Non-blocking I/O + single-threaded event loop + libuv thread pool for fs/crypto.",
         "follow_up": "When would you reach for `worker_threads` or child processes?"},
        {"question": "Explain Node.js streams. What are the four types and how does backpressure work?",
         "difficulty": "medium", "topic": "Node.js Streams",
         "hint": "Readable, Writable, Duplex, Transform; backpressure via .write() return value.",
         "follow_up": "How do you pipe streams safely to avoid memory leaks?"},
    ],

    "flask": [
        {"question": "Explain Flask's application context and request context — what is the difference?",
         "difficulty": "medium", "topic": "Flask Internals",
         "hint": "App context (g, current_app) vs. request context (request, session, g).",
         "follow_up": "How are these contexts managed in tests using `with app.test_request_context()`?"},
        {"question": "How would you structure a large Flask application using Blueprints?",
         "difficulty": "medium", "topic": "Flask Architecture",
         "hint": "Blueprints bundle routes, templates, and static files into reusable modules.",
         "follow_up": "How do you share database models and extensions across blueprints?"},
        {"question": "How does Flask handle authentication? Compare session-based vs. JWT approaches.",
         "difficulty": "medium", "topic": "Flask Auth",
         "hint": "Sessions use signed cookies (server stores nothing); JWTs are stateless.",
         "follow_up": "How would you implement refresh token rotation securely?"},
        {"question": "How would you implement rate limiting and response caching in a Flask REST API?",
         "difficulty": "hard", "topic": "Flask Performance",
         "hint": "flask-limiter + Redis for rate limiting; flask-caching for memoised responses.",
         "follow_up": "How do you handle cache invalidation when underlying data changes?"},
    ],

    "django": [
        {"question": "How does Django ORM work? Explain querysets, lazy evaluation, and the N+1 problem.",
         "difficulty": "medium", "topic": "Django ORM",
         "hint": "Querysets are lazy — SQL executes when the queryset is evaluated.",
         "follow_up": "How do `select_related` and `prefetch_related` solve the N+1 problem?"},
        {"question": "Explain Django signals. When should you use them and when should you avoid them?",
         "difficulty": "medium", "topic": "Django Signals",
         "hint": "post_save/pre_delete for decoupled side effects; test carefully.",
         "follow_up": "What debugging challenges arise from using signals extensively?"},
        {"question": "How does Django handle database migrations? Explain makemigrations vs. migrate.",
         "difficulty": "easy", "topic": "Django Migrations",
         "hint": "makemigrations detects model changes; migrate applies them to the DB.",
         "follow_up": "How do you safely run migrations in production with zero downtime?"},
    ],

    "fastapi": [
        {"question": "How does FastAPI achieve high performance? Explain its async support.",
         "difficulty": "medium", "topic": "FastAPI Architecture",
         "hint": "Built on Starlette (ASGI) and Pydantic; `async def` runs in the event loop.",
         "follow_up": "When should you use `async def` vs. regular `def` in FastAPI route handlers?"},
        {"question": "How does FastAPI's dependency injection system work?",
         "difficulty": "medium", "topic": "FastAPI DI",
         "hint": "`Depends()` injects callable results into route handlers at request time.",
         "follow_up": "How would you implement per-request database sessions using DI?"},
    ],

    "sql": [
        {"question": "Explain INNER JOIN, LEFT JOIN, RIGHT JOIN, and FULL OUTER JOIN with examples.",
         "difficulty": "easy", "topic": "SQL Joins",
         "hint": "INNER returns matched rows only; LEFT keeps all left-table rows.",
         "follow_up": "When would you use a CROSS JOIN or SELF JOIN?"},
        {"question": "What are window functions? Write a query ranking employees by salary within each department.",
         "difficulty": "medium", "topic": "SQL Window Functions",
         "hint": "ROW_NUMBER(), RANK(), DENSE_RANK() with OVER(PARTITION BY dept ORDER BY salary DESC).",
         "follow_up": "What is the difference between RANK() and DENSE_RANK()?"},
        {"question": "How would you optimise a slow SQL query? Walk through your analysis process.",
         "difficulty": "hard", "topic": "SQL Performance",
         "hint": "EXPLAIN ANALYZE → identify full scans → add indexes → review join order.",
         "follow_up": "When can an index make a query slower, not faster?"},
        {"question": "Write a recursive CTE to traverse an employee hierarchy (manager → reports).",
         "difficulty": "hard", "topic": "SQL Advanced",
         "hint": "WITH RECURSIVE cte AS (base UNION ALL recursive member)",
         "follow_up": "What are the performance considerations vs. an adjacency list approach?"},
        {"question": "Explain database normalisation — 1NF through BCNF. When would you deliberately denormalise?",
         "difficulty": "medium", "topic": "Database Design",
         "hint": "Normalise for write integrity; denormalise for read performance.",
         "follow_up": "What is a materialised view and when would you use one?"},
    ],

    "docker": [
        {"question": "Explain Docker architecture — daemon, images, containers, and registries.",
         "difficulty": "easy", "topic": "Docker Fundamentals",
         "hint": "Dockerfile → Image (layers) → Container (running instance).",
         "follow_up": "What is the difference between CMD and ENTRYPOINT in a Dockerfile?"},
        {"question": "Write a production-ready multi-stage Dockerfile for a Python Flask application.",
         "difficulty": "medium", "topic": "Dockerfile",
         "hint": "Build stage installs deps; final stage copies only the app and a slim base image.",
         "follow_up": "How does multi-stage building reduce image size and attack surface?"},
        {"question": "How do you manage secrets in Docker? Compare env vars, Docker secrets, and Vault.",
         "difficulty": "hard", "topic": "Docker Security",
         "hint": "Docker secrets mount as tmpfs files; env vars visible in process list and `docker inspect`.",
         "follow_up": "What is the principle of least privilege in container security?"},
    ],

    "kubernetes": [
        {"question": "Explain Kubernetes architecture — control plane vs. worker node components.",
         "difficulty": "medium", "topic": "Kubernetes Architecture",
         "hint": "API server, etcd, scheduler, controller-manager vs. kubelet, kube-proxy, runtime.",
         "follow_up": "What happens end-to-end when you run `kubectl apply -f deployment.yaml`?"},
        {"question": "What is the difference between Deployment, StatefulSet, DaemonSet, and Job?",
         "difficulty": "medium", "topic": "Kubernetes Workloads",
         "hint": "Stateless vs. stable identity vs. per-node vs. batch.",
         "follow_up": "Why would you use a StatefulSet for a database instead of a Deployment?"},
        {"question": "Explain HPA (Horizontal Pod Autoscaler). How does it make scaling decisions?",
         "difficulty": "hard", "topic": "Kubernetes Scaling",
         "hint": "HPA polls metrics-server; compares current vs. target metric; adjusts replicas.",
         "follow_up": "How would you configure autoscaling on a custom metric (e.g., queue depth)?"},
        {"question": "What are Kubernetes NetworkPolicies and how do you implement zero-trust networking?",
         "difficulty": "hard", "topic": "Kubernetes Security",
         "hint": "Default: all pods can communicate; NetworkPolicy is a whitelist.",
         "follow_up": "How does a service mesh (Istio/Linkerd) extend NetworkPolicy?"},
    ],

    "machine learning": [
        {"question": "Explain the bias-variance tradeoff. How do you diagnose high bias vs. high variance?",
         "difficulty": "medium", "topic": "ML Fundamentals",
         "hint": "Learning curves reveal underfitting vs. overfitting.",
         "follow_up": "How does ensemble learning address bias-variance?"},
        {"question": "Explain L1 vs. L2 regularisation. When would you prefer each?",
         "difficulty": "medium", "topic": "ML Regularisation",
         "hint": "L1 (Lasso) produces sparse weights; L2 (Ridge) shrinks all weights uniformly.",
         "follow_up": "What is Elastic Net and when is it useful?"},
        {"question": "How do you handle class imbalance in a classification problem?",
         "difficulty": "medium", "topic": "ML Data",
         "hint": "SMOTE, class weights, threshold tuning, undersampling, or ensemble methods.",
         "follow_up": "When would you use F1 over AUC-ROC or Precision-Recall curve?"},
        {"question": "Explain cross-validation strategies — k-fold, stratified k-fold, and time-series split.",
         "difficulty": "medium", "topic": "ML Evaluation",
         "hint": "Time-series split prevents data leakage by never training on future data.",
         "follow_up": "What is data leakage and why is it so dangerous in ML pipelines?"},
        {"question": "Explain the transformer architecture. What is self-attention and why is it powerful?",
         "difficulty": "hard", "topic": "Deep Learning",
         "hint": "Q/K/V matrices; each token attends to all others — captures long-range dependencies.",
         "follow_up": "What is positional encoding and why is it needed in transformers?"},
    ],

    "data science": [
        {"question": "Explain the difference between correlation and causation with a concrete example.",
         "difficulty": "easy", "topic": "Statistics",
         "hint": "Ice cream sales correlate with drowning rates — both driven by summer heat.",
         "follow_up": "How would you design an experiment to establish causation?"},
        {"question": "Walk through an end-to-end A/B test — from hypothesis to statistical conclusion.",
         "difficulty": "medium", "topic": "Experimentation",
         "hint": "Define metric, compute sample size (power/significance), run test, check p-value.",
         "follow_up": "What is multiple testing correction and when is it necessary?"},
        {"question": "Explain the Central Limit Theorem and its practical importance.",
         "difficulty": "medium", "topic": "Statistics",
         "hint": "Sample mean distribution converges to normal as n → ∞, regardless of population.",
         "follow_up": "When does the CLT NOT apply well?"},
    ],

    "aws": [
        {"question": "Explain the AWS shared responsibility model.",
         "difficulty": "easy", "topic": "AWS Security",
         "hint": "AWS: security OF the cloud; Customer: security IN the cloud.",
         "follow_up": "In a managed RDS instance, what security responsibilities remain with the customer?"},
        {"question": "Design a highly available, fault-tolerant web application on AWS.",
         "difficulty": "hard", "topic": "AWS Architecture",
         "hint": "Route 53 → CloudFront → ALB → ECS across AZs → RDS Multi-AZ → ElastiCache.",
         "follow_up": "How would you achieve 99.99% availability and what does that mean in downtime/year?"},
        {"question": "Explain S3 storage classes and lifecycle policies.",
         "difficulty": "medium", "topic": "AWS Storage",
         "hint": "Standard → IA → Glacier → Deep Archive, ordered by access frequency and cost.",
         "follow_up": "What is S3 Intelligent-Tiering and when is it cost-effective?"},
    ],

    "system design": [
        {"question": "Design a URL shortener like bit.ly. Cover data model, API, and scaling strategy.",
         "difficulty": "medium", "topic": "System Design",
         "hint": "Base62 encoding, Redis cache, consistent hashing for horizontal scaling.",
         "follow_up": "How would you handle 100 million shortening requests per day?"},
        {"question": "Design a distributed rate limiter that works across multiple servers.",
         "difficulty": "hard", "topic": "System Design",
         "hint": "Token bucket or sliding window + Redis with atomic INCR+EXPIRE or Lua scripts.",
         "follow_up": "What are the consistency trade-offs in a distributed rate limiter?"},
        {"question": "How would you design a real-time notification system (email, SMS, push) at scale?",
         "difficulty": "hard", "topic": "System Design",
         "hint": "Message queue (Kafka), fan-out service, delivery guarantees, idempotency keys.",
         "follow_up": "How do you guarantee at-least-once vs. exactly-once notification delivery?"},
    ],

    "git": [
        {"question": "Explain `git rebase` vs. `git merge`. When do you choose one over the other?",
         "difficulty": "medium", "topic": "Git Workflow",
         "hint": "Rebase rewrites history (linear); merge preserves history with a merge commit.",
         "follow_up": "What is interactive rebase and what are the risks of rebasing shared branches?"},
    ],

    "ci/cd": [
        {"question": "Describe a CI/CD pipeline for a microservices application with multiple teams.",
         "difficulty": "medium", "topic": "CI/CD Design",
         "hint": "Build → Unit Test → Integration Test → Security Scan → Deploy → Smoke Test.",
         "follow_up": "How would you implement blue-green or canary deployments?"},
        {"question": "How do you handle database migrations in a CI/CD pipeline without downtime?",
         "difficulty": "hard", "topic": "CI/CD Database",
         "hint": "Expand-contract pattern: backward-compatible migration first, then code, then cleanup.",
         "follow_up": "What is the risk of running `migrate` before code deployment vs. after?"},
    ],

    "terraform": [
        {"question": "Explain Terraform state. What are remote backends and why are they critical for teams?",
         "difficulty": "medium", "topic": "Terraform State",
         "hint": "State maps HCL resources to real infrastructure; remote state enables collaboration + locking.",
         "follow_up": "How do state locking and workspaces enable parallel development?"},
        {"question": "What is the Terraform plan/apply lifecycle? Explain idempotency.",
         "difficulty": "easy", "topic": "Terraform Fundamentals",
         "hint": "Plan shows a dry-run diff; apply executes; idempotency means applying twice changes nothing.",
         "follow_up": "How does Terraform detect and handle resource drift?"},
    ],

    "nlp": [
        {"question": "Explain tokenisation strategies — word, subword (BPE/WordPiece), and character.",
         "difficulty": "medium", "topic": "NLP Fundamentals",
         "hint": "Subword handles out-of-vocabulary words; used in BERT, GPT, T5.",
         "follow_up": "How does byte-pair encoding (BPE) actually work step by step?"},
        {"question": "How does BERT work? Explain masked language modelling and its pre-training objectives.",
         "difficulty": "hard", "topic": "Transformers",
         "hint": "Bidirectional encoder; masked 15% of tokens; also trained on Next Sentence Prediction.",
         "follow_up": "How do you fine-tune BERT for a text classification task?"},
    ],

    "cybersecurity": [
        {"question": "Explain the OWASP Top 10. Walk through SQL injection — attack vector and prevention.",
         "difficulty": "medium", "topic": "Application Security",
         "hint": "Parameterised queries (prepared statements) are the primary mitigation.",
         "follow_up": "What is second-order SQL injection and why is it harder to catch?"},
        {"question": "What is a buffer overflow and how do modern OS-level mitigations address it?",
         "difficulty": "hard", "topic": "System Security",
         "hint": "ASLR, stack canaries, NX/DEP bits prevent or detect classic overflows.",
         "follow_up": "What is return-oriented programming (ROP) and why does it bypass NX?"},
    ],
}


# ─────────────────────────────────────────────────────────────────────────────
# HR / Behavioral question bank
# ─────────────────────────────────────────────────────────────────────────────
_HR_QUESTIONS: list[dict] = [
    {"question": "Tell me about yourself and your professional journey.",
     "category": "introduction", "format": "open",
     "tip": "Keep it 90 seconds: past → present → future. Tailor to the role."},
    {"question": "Why are you interested in this role and our company?",
     "category": "motivation", "format": "open",
     "tip": "Show you researched the company — products, culture, recent news."},
    {"question": "Where do you see yourself professionally in 3–5 years?",
     "category": "career_goals", "format": "open",
     "tip": "Align your growth with what this role enables — avoid clichés."},
    {"question": "Tell me about a time you faced a significant technical challenge. How did you approach it?",
     "category": "behavioral", "format": "STAR",
     "tip": "Use STAR: Situation, Task, Action, Result. Quantify the outcome."},
    {"question": "Describe a situation where you disagreed with a teammate or manager. How was it resolved?",
     "category": "conflict", "format": "STAR",
     "tip": "Focus on resolution and professional communication, not on being right."},
    {"question": "Tell me about your most impactful project — your role and the measurable outcome.",
     "category": "achievement", "format": "STAR",
     "tip": "Numbers matter: latency reduced by X%, revenue impact, users served."},
    {"question": "How do you stay current with new technologies and industry trends?",
     "category": "learning", "format": "open",
     "tip": "Show consistency — blogs, courses, open-source, side projects, conferences."},
    {"question": "Describe a time when you had to meet a tight deadline. How did you prioritise?",
     "category": "time_management", "format": "STAR",
     "tip": "Show a structured prioritisation framework (MoSCoW, Eisenhower matrix)."},
    {"question": "How do you handle constructive feedback from peers or managers?",
     "category": "feedback", "format": "open",
     "tip": "Demonstrate active listening and a growth mindset with a real example."},
    {"question": "Tell me about a time you failed. What did you learn and how did it change your behaviour?",
     "category": "growth", "format": "STAR",
     "tip": "Own the failure clearly. The lesson and behaviour change are what matter."},
    {"question": "Describe a time you had to learn a new technology quickly under pressure.",
     "category": "adaptability", "format": "STAR",
     "tip": "Structure: what you didn't know → how you learned → what you shipped."},
    {"question": "What are your key strengths, and what is one area you are actively working to improve?",
     "category": "self_assessment", "format": "open",
     "tip": "Be specific and candid. For weaknesses, show the improvement plan."},
    {"question": "Have you ever had to convince a senior stakeholder to change direction? How did you do it?",
     "category": "leadership", "format": "STAR",
     "tip": "Use data and empathy — show you understood their concerns before countering."},
    {"question": "Describe a time you proactively identified and solved a problem no one else had noticed.",
     "category": "initiative", "format": "STAR",
     "tip": "Shows ownership mindset. Quantify the problem's impact before and after."},
    {"question": "How do you approach code reviews — both as reviewer and as the author being reviewed?",
     "category": "technical_culture", "format": "open",
     "tip": "Balance rigour with empathy. Show both perspectives."},
    {"question": "Describe a situation where you had to collaborate with a difficult colleague.",
     "category": "teamwork", "format": "STAR",
     "tip": "Focus on empathy, communication, and reaching a productive outcome."},
    {"question": "What motivates you most in your day-to-day work?",
     "category": "motivation", "format": "open",
     "tip": "Tie personal motivation to the company's mission or the technical depth of the role."},
    {"question": "Why are you considering leaving your current position?",
     "category": "transition", "format": "open",
     "tip": "Stay positive — frame it as moving towards something, not running away."},
    {"question": "Describe your ideal working style — independent, collaborative, or a mix?",
     "category": "culture_fit", "format": "open",
     "tip": "Be genuine. Align with the team's stated working style if you know it."},
    {"question": "What does good engineering culture look like to you?",
     "category": "culture_fit", "format": "open",
     "tip": "Mention psychological safety, code quality standards, feedback culture, and autonomy."},
]


# ─────────────────────────────────────────────────────────────────────────────
# Project viva question templates  ({project_name}, {technology}, {alternative})
# ─────────────────────────────────────────────────────────────────────────────
_VIVA_TEMPLATES: list[dict] = [
    {"template": "Walk me through the overall architecture of {project_name}. Why did you structure it this way?",
     "category": "architecture", "difficulty": "medium"},
    {"template": "What were the main technical challenges you faced while building {project_name} and how did you resolve them?",
     "category": "problem_solving", "difficulty": "medium"},
    {"template": "Why did you choose {technology} for {project_name} over alternatives like {alternative}?",
     "category": "decision_making", "difficulty": "medium"},
    {"template": "How would you scale {project_name} from 1,000 to 1 million users? Which component would bottleneck first?",
     "category": "scalability", "difficulty": "hard"},
    {"template": "What security vulnerabilities could exist in {project_name} and how have you addressed them?",
     "category": "security", "difficulty": "hard"},
    {"template": "Walk me through the data model of {project_name}. What trade-offs did you make in the schema design?",
     "category": "data", "difficulty": "medium"},
    {"template": "How would you add a major new feature to {project_name} while minimising the risk of regressions?",
     "category": "engineering", "difficulty": "medium"},
    {"template": "What testing strategy did you use for {project_name}? How would you improve test coverage?",
     "category": "testing", "difficulty": "medium"},
    {"template": "If you rewrote {project_name} today, what would you do differently and why?",
     "category": "retrospective", "difficulty": "easy"},
    {"template": "What is the most performance-critical operation in {project_name}? How did you profile and optimise it?",
     "category": "performance", "difficulty": "hard"},
    {"template": "How does {project_name} handle errors, partial failures, and unexpected input gracefully?",
     "category": "reliability", "difficulty": "medium"},
    {"template": "How would you add production-grade observability (logging, metrics, tracing) to {project_name}?",
     "category": "operations", "difficulty": "hard"},
]


# ─────────────────────────────────────────────────────────────────────────────
# MCQ bank  (key = lowercase skill)
# ─────────────────────────────────────────────────────────────────────────────
_MCQ_BANK: dict[str, list[dict]] = {
    "python": [
        {"question": "What is the output of `bool([])` in Python?",
         "options": ["A) True", "B) False", "C) None", "D) TypeError"],
         "answer": "B", "difficulty": "easy", "topic": "Python",
         "explanation": "Empty collections are falsy in Python."},
        {"question": "Which data structure underlies Python's `dict`?",
         "options": ["A) Red-Black Tree", "B) Hash Table", "C) B-Tree", "D) Skip List"],
         "answer": "B", "difficulty": "easy", "topic": "Python",
         "explanation": "Python dicts are hash maps; average O(1) lookup."},
        {"question": "What does `{}` create in Python?",
         "options": ["A) An empty set", "B) An empty dict", "C) A frozenset", "D) A tuple"],
         "answer": "B", "difficulty": "easy", "topic": "Python",
         "explanation": "Use `set()` for an empty set; `{}` creates an empty dict."},
        {"question": "What is the time complexity of `x in some_list` vs. `x in some_set`?",
         "options": ["A) O(1) for both", "B) O(n) list, O(1) set", "C) O(log n) for both", "D) O(1) list, O(n) set"],
         "answer": "B", "difficulty": "medium", "topic": "Python",
         "explanation": "List search is linear scan; set uses hash lookup."},
        {"question": "Which statement about Python's GIL is TRUE?",
         "options": [
             "A) GIL is released during CPU-bound computation",
             "B) GIL is released during I/O operations",
             "C) GIL prevents all threading",
             "D) GIL applies only to C extensions"],
         "answer": "B", "difficulty": "medium", "topic": "Python",
         "explanation": "I/O operations release the GIL, so threading helps for I/O-bound tasks."},
    ],
    "sql": [
        {"question": "What does the `HAVING` clause filter?",
         "options": ["A) Individual rows before GROUP BY", "B) Groups after GROUP BY", "C) Joined tables", "D) Indexed columns only"],
         "answer": "B", "difficulty": "easy", "topic": "SQL",
         "explanation": "HAVING filters aggregate results; WHERE filters rows before aggregation."},
        {"question": "Which JOIN returns only rows with a match in BOTH tables?",
         "options": ["A) LEFT JOIN", "B) RIGHT JOIN", "C) INNER JOIN", "D) FULL OUTER JOIN"],
         "answer": "C", "difficulty": "easy", "topic": "SQL",
         "explanation": "INNER JOIN is the intersection — only matched rows appear."},
        {"question": "What is the logical query processing order in SQL?",
         "options": [
             "A) SELECT → FROM → WHERE → GROUP BY → HAVING → ORDER BY",
             "B) FROM → WHERE → GROUP BY → HAVING → SELECT → ORDER BY",
             "C) FROM → SELECT → WHERE → GROUP BY → ORDER BY",
             "D) WHERE → FROM → SELECT → GROUP BY"],
         "answer": "B", "difficulty": "hard", "topic": "SQL",
         "explanation": "Logical processing order differs from written order — FROM is first, SELECT is near-last."},
        {"question": "What distinguishes `RANK()` from `DENSE_RANK()`?",
         "options": [
             "A) RANK skips numbers after ties; DENSE_RANK does not",
             "B) DENSE_RANK skips numbers after ties; RANK does not",
             "C) They are identical",
             "D) RANK only works within partitions"],
         "answer": "A", "difficulty": "medium", "topic": "SQL",
         "explanation": "RANK(1,1,3); DENSE_RANK(1,1,2) — dense never skips."},
    ],
    "docker": [
        {"question": "What is the purpose of a `.dockerignore` file?",
         "options": ["A) Ignore containers at runtime", "B) Exclude files from the build context", "C) Skip layers in Dockerfile", "D) Prevent container networking"],
         "answer": "B", "difficulty": "easy", "topic": "Docker",
         "explanation": ".dockerignore reduces the build context sent to the Docker daemon."},
        {"question": "Which command shows ALL containers, including stopped ones?",
         "options": ["A) docker ps", "B) docker ps -a", "C) docker container list", "D) docker images"],
         "answer": "B", "difficulty": "easy", "topic": "Docker",
         "explanation": "`docker ps` shows running; `-a` flag includes stopped containers."},
        {"question": "What is the difference between CMD and ENTRYPOINT in a Dockerfile?",
         "options": [
             "A) CMD can be overridden at run time; ENTRYPOINT cannot easily be",
             "B) ENTRYPOINT can be overridden; CMD cannot",
             "C) They are identical",
             "D) CMD sets env vars; ENTRYPOINT sets the binary"],
         "answer": "A", "difficulty": "medium", "topic": "Docker",
         "explanation": "CMD provides default args that can be replaced; ENTRYPOINT defines the fixed executable."},
    ],
    "machine learning": [
        {"question": "Which metric is most appropriate for an imbalanced binary classification problem?",
         "options": ["A) Accuracy", "B) MSE", "C) F1-Score / AUC-ROC", "D) R²"],
         "answer": "C", "difficulty": "medium", "topic": "ML",
         "explanation": "Accuracy is misleading with imbalanced classes; F1 and AUC-ROC are robust."},
        {"question": "What problem does dropout regularisation solve in neural networks?",
         "options": ["A) Vanishing gradients", "B) Overfitting", "C) Slow convergence", "D) Class imbalance"],
         "answer": "B", "difficulty": "medium", "topic": "ML",
         "explanation": "Dropout randomly deactivates neurons during training, preventing co-adaptation."},
        {"question": "Random Forest is based on which ensemble technique?",
         "options": ["A) Boosting", "B) Bagging with feature randomness", "C) Stacking", "D) Gradient descent on trees"],
         "answer": "B", "difficulty": "medium", "topic": "ML",
         "explanation": "Random Forest = bootstrap aggregating (bagging) of decision trees with random feature subsets."},
        {"question": "What does 'data leakage' mean in an ML pipeline?",
         "options": [
             "A) Training data is accidentally deleted",
             "B) Information from the test set influences training",
             "C) The model is deployed without testing",
             "D) Features are correlated with each other"],
         "answer": "B", "difficulty": "hard", "topic": "ML",
         "explanation": "Leakage causes overly optimistic evaluation and poor real-world performance."},
    ],
    "react": [
        {"question": "Which hook would you use to avoid recreating a function on every render?",
         "options": ["A) useState", "B) useEffect", "C) useCallback", "D) useRef"],
         "answer": "C", "difficulty": "medium", "topic": "React",
         "explanation": "useCallback memoises a function reference; it only changes when dependencies change."},
        {"question": "What is the correct dependency array for a useEffect that runs only on mount?",
         "options": ["A) No dependency array", "B) [undefined]", "C) []", "D) [null]"],
         "answer": "C", "difficulty": "easy", "topic": "React",
         "explanation": "An empty array `[]` means no reactive dependencies — effect runs once after mount."},
    ],
}


# ─────────────────────────────────────────────────────────────────────────────
# Coding question bank by role
# ─────────────────────────────────────────────────────────────────────────────
_CODING_QUESTIONS: dict[str, list[dict]] = {
    "software_engineer": [
        {"type": "DSA", "difficulty": "easy", "topic": "Hash Maps", "time_limit": "15 min",
         "question": "Given an integer array and a target, return indices of two numbers that add up to the target.",
         "hint": "For each element x, check if (target - x) exists in a hash map.",
         "complexity": "O(n) time, O(n) space"},
        {"type": "DSA", "difficulty": "easy", "topic": "Strings", "time_limit": "15 min",
         "question": "Determine if a string is a palindrome, ignoring non-alphanumeric characters and case.",
         "hint": "Two-pointer approach from both ends.",
         "complexity": "O(n) time, O(1) space"},
        {"type": "DSA", "difficulty": "medium", "topic": "Binary Trees", "time_limit": "25 min",
         "question": "Find the lowest common ancestor (LCA) of two nodes in a binary tree.",
         "hint": "Post-order DFS — return the node if it equals p or q; propagate upward.",
         "complexity": "O(n) time"},
        {"type": "DSA", "difficulty": "medium", "topic": "Dynamic Programming", "time_limit": "30 min",
         "question": "Find the length of the longest increasing subsequence (LIS) in an array.",
         "hint": "DP O(n²) works; patience sort gives O(n log n).",
         "complexity": "O(n log n) optimal"},
        {"type": "DSA", "difficulty": "medium", "topic": "Sliding Window", "time_limit": "25 min",
         "question": "Find the maximum sum subarray of size k.",
         "hint": "Maintain a running sum; slide the window by subtracting leftmost and adding rightmost.",
         "complexity": "O(n) time"},
        {"type": "DSA", "difficulty": "hard", "topic": "Graphs", "time_limit": "40 min",
         "question": "Find all strongly connected components in a directed graph.",
         "hint": "Kosaraju's algorithm: two-pass DFS on original and transposed graph.",
         "complexity": "O(V + E)"},
        {"type": "OOP", "difficulty": "medium", "topic": "Design Patterns", "time_limit": "25 min",
         "question": "Implement the Observer pattern. Show a concrete event system where multiple subscribers react to state changes.",
         "hint": "Subject maintains a list of observers; calls notify() on state change.",
         "complexity": "O(n) per notification"},
        {"type": "System Design", "difficulty": "medium", "topic": "API Design", "time_limit": "45 min",
         "question": "Design a RESTful API for a ride-sharing service. Cover data models, endpoints, authentication, and error handling.",
         "hint": "Consider pagination, idempotency, versioning, and status codes.",
         "complexity": "Design question"},
        {"type": "System Design", "difficulty": "hard", "topic": "Scalability", "time_limit": "60 min",
         "question": "Design a distributed job scheduler that guarantees exactly-once execution for millions of jobs per day.",
         "hint": "Leader election, idempotency keys, distributed locks (Redis/ZooKeeper), dead-letter queues.",
         "complexity": "Design question"},
    ],
    "data_scientist": [
        {"type": "SQL", "difficulty": "medium", "topic": "Window Functions", "time_limit": "15 min",
         "question": "Find the second highest salary per department. Handle ties correctly.",
         "hint": "DENSE_RANK() OVER (PARTITION BY department ORDER BY salary DESC) = 2",
         "complexity": "O(n log n)"},
        {"type": "SQL", "difficulty": "hard", "topic": "Self Join", "time_limit": "25 min",
         "question": "Find customers whose second purchase amount exceeded their first purchase amount.",
         "hint": "ROW_NUMBER() to rank purchases per customer, then self-join on customer_id.",
         "complexity": "O(n log n)"},
        {"type": "Statistics", "difficulty": "medium", "topic": "A/B Testing", "time_limit": "20 min",
         "question": "Conversion rate A: 4% (n=2000), B: 5% (n=2000). Is B statistically better at 95% confidence?",
         "hint": "Two-proportion z-test. Compute pooled p̂, z-statistic, then compare to critical value 1.96.",
         "complexity": "Statistical test"},
        {"type": "ML Coding", "difficulty": "medium", "topic": "Cross Validation", "time_limit": "30 min",
         "question": "Implement k-fold cross-validation from scratch (without sklearn). Return mean ± std accuracy.",
         "hint": "Split into k folds; train on k-1, validate on 1, rotate k times.",
         "complexity": "O(k × n × training_cost)"},
        {"type": "Python/Pandas", "difficulty": "easy", "topic": "Data Manipulation", "time_limit": "15 min",
         "question": "Given a DataFrame with user purchase history, compute each user's average inter-purchase interval in days.",
         "hint": "Sort by (user, date); groupby user; apply diff() on date column.",
         "complexity": "O(n log n)"},
        {"type": "ML Coding", "difficulty": "hard", "topic": "Feature Engineering", "time_limit": "40 min",
         "question": "You have a raw clickstream dataset. Design and implement a feature extraction pipeline for a CTR prediction model.",
         "hint": "Time-based features, session aggregations, categorical encoding, interaction features.",
         "complexity": "Design + implementation"},
    ],
    "backend_developer": [
        {"type": "System Design", "difficulty": "medium", "topic": "Caching Strategy", "time_limit": "30 min",
         "question": "Design a caching layer for a high-read REST API. Compare write-through, write-behind, and cache-aside patterns.",
         "hint": "Consider consistency requirements, cache eviction (LRU/LFU), TTL policies.",
         "complexity": "Design question"},
        {"type": "Database", "difficulty": "medium", "topic": "Indexing", "time_limit": "20 min",
         "question": "Users table has 50M rows. A query filters on (country, age, is_active). What indexes would you create?",
         "hint": "Composite index; put highest-selectivity column first; consider partial indexes.",
         "complexity": "Design question"},
        {"type": "API Design", "difficulty": "medium", "topic": "Idempotency", "time_limit": "25 min",
         "question": "Design idempotent payment endpoints to safely handle duplicate POST requests.",
         "hint": "Idempotency key in header; store processed key → response in Redis with TTL.",
         "complexity": "Design question"},
        {"type": "DSA", "difficulty": "medium", "topic": "Rate Limiting", "time_limit": "25 min",
         "question": "Implement a thread-safe rate limiter using the token bucket algorithm.",
         "hint": "Track token count and last refill timestamp; use atomic compare-and-swap for thread safety.",
         "complexity": "O(1) per check"},
        {"type": "Concurrency", "difficulty": "hard", "topic": "Async", "time_limit": "30 min",
         "question": "Implement the producer-consumer pattern using Python asyncio with a bounded queue.",
         "hint": "asyncio.Queue(maxsize=N), async def producer, async def consumer, asyncio.gather.",
         "complexity": "O(n) for n messages"},
    ],
    "devops": [
        {"type": "Scripting", "difficulty": "easy", "topic": "Bash", "time_limit": "15 min",
         "question": "Write a Bash script that monitors disk usage and prints an alert when any partition exceeds 80%.",
         "hint": "Parse `df -h` output with `awk`; extract usage percentage; compare numerically.",
         "complexity": "O(partitions)"},
        {"type": "Infrastructure", "difficulty": "medium", "topic": "Terraform", "time_limit": "35 min",
         "question": "Write Terraform to create a VPC with public/private subnets, NAT gateway, and an EC2 in the private subnet.",
         "hint": "Resources: aws_vpc, aws_subnet, aws_internet_gateway, aws_nat_gateway, aws_route_table, aws_instance.",
         "complexity": "Design + IaC"},
        {"type": "CI/CD", "difficulty": "medium", "topic": "GitHub Actions", "time_limit": "25 min",
         "question": "Design a GitHub Actions pipeline: pytest → flake8 → Docker build → push to ECR → deploy to EKS.",
         "hint": "Job dependencies via `needs`; OIDC auth for AWS; docker/build-push-action.",
         "complexity": "Design question"},
        {"type": "Kubernetes", "difficulty": "hard", "topic": "Troubleshooting", "time_limit": "30 min",
         "question": "A pod is stuck in CrashLoopBackOff. Walk through your complete troubleshooting process.",
         "hint": "kubectl describe pod → kubectl logs --previous → events → resource limits → init containers.",
         "complexity": "Debugging question"},
        {"type": "Scripting", "difficulty": "medium", "topic": "Python DevOps", "time_limit": "20 min",
         "question": "Write a Python script that polls an AWS SQS queue and processes messages concurrently using a thread pool.",
         "hint": "boto3.client('sqs'), concurrent.futures.ThreadPoolExecutor, visibility timeout management.",
         "complexity": "O(queue_depth)"},
    ],
}


# ─────────────────────────────────────────────────────────────────────────────
# Study resources  (key = lowercase skill fragment)
# ─────────────────────────────────────────────────────────────────────────────
_STUDY_RESOURCES: dict[str, dict] = {
    "python":          {"free": ["Python.org docs", "Real Python", "CS50P (Harvard)"],
                        "paid": ["Fluent Python (Book)", "Python Crash Course"],
                        "practice": ["LeetCode Python track", "Exercism Python"],
                        "daily_hours": 2},
    "machine learning":{"free": ["Andrew Ng ML Specialisation (audit)", "fast.ai", "StatQuest YouTube"],
                        "paid": ["Hands-On ML with Scikit-Learn & TF (Book)", "Deep Learning Specialisation"],
                        "practice": ["Kaggle competitions", "Papers With Code notebooks"],
                        "daily_hours": 3},
    "system design":   {"free": ["System Design Primer (GitHub)", "ByteByteGo YouTube", "High Scalability Blog"],
                        "paid": ["Designing Data-Intensive Applications (Book)", "Grokking System Design"],
                        "practice": ["Draw architecture diagrams", "AWS Well-Architected examples"],
                        "daily_hours": 2},
    "docker":          {"free": ["Docker Official Docs", "Play With Docker", "TechWorld with Nana YouTube"],
                        "paid": ["Docker Deep Dive (Book)", "Udemy Docker Mastery"],
                        "practice": ["Dockerize 3 personal projects"],
                        "daily_hours": 1.5},
    "kubernetes":      {"free": ["Kubernetes Official Docs", "KodeKloud free labs", "TechWorld with Nana YouTube"],
                        "paid": ["CKA on KodeKloud", "Kubernetes in Action (Book)"],
                        "practice": ["Minikube local cluster", "Killer.sh exam simulators"],
                        "daily_hours": 2},
    "sql":             {"free": ["SQLZoo", "Mode Analytics SQL Tutorial", "PostgreSQL Docs"],
                        "paid": ["Learning SQL (Book)", "Udemy SQL Bootcamp"],
                        "practice": ["LeetCode SQL", "Stratascratch", "HackerRank SQL"],
                        "daily_hours": 1.5},
    "aws":             {"free": ["AWS Skill Builder (free tier)", "FreeCodeCamp AWS YouTube", "AWS Docs"],
                        "paid": ["Udemy AWS Solutions Architect (Stephane Maarek)", "A Cloud Guru"],
                        "practice": ["AWS Free Tier hands-on", "AWS Workshop Studio"],
                        "daily_hours": 2},
    "react":           {"free": ["React.dev official docs", "Scrimba React", "Traversy Media YouTube"],
                        "paid": ["The Joy of React", "React Complete Guide (Udemy)"],
                        "practice": ["Frontend Mentor challenges", "Build 3 projects"],
                        "daily_hours": 2},
    "data structures": {"free": ["Neetcode.io", "LeetCode Free", "CS61B Berkeley YouTube"],
                        "paid": ["Cracking the Coding Interview (Book)", "AlgoExpert"],
                        "practice": ["Neetcode 150 list", "Daily LeetCode"],
                        "daily_hours": 2},
    "terraform":       {"free": ["Terraform Docs (developer.hashicorp.com)", "FreeCodeCamp Terraform YouTube"],
                        "paid": ["HashiCorp Terraform Associate Prep", "Udemy Terraform"],
                        "practice": ["Terraform Registry examples", "Build a VPC from scratch"],
                        "daily_hours": 1.5},
    "django":          {"free": ["Django Official Tutorial", "Django Girls Tutorial"],
                        "paid": ["Django for Professionals (Book)", "Udemy Django Bootcamp"],
                        "practice": ["Build a REST API with DRF", "Contribute to Django-based OSS"],
                        "daily_hours": 2},
    "javascript":      {"free": ["javascript.info", "MDN Web Docs", "Eloquent JavaScript (free online)"],
                        "paid": ["You Don't Know JS (Book series)", "JavaScript Complete Guide (Udemy)"],
                        "practice": ["JSChallenger", "Frontend Mentor", "LeetCode JS"],
                        "daily_hours": 2},
    "cybersecurity":   {"free": ["TryHackMe (free rooms)", "OWASP Top 10 guide", "Professor Messer YouTube"],
                        "paid": ["CompTIA Security+ prep", "Offensive Security courses"],
                        "practice": ["TryHackMe paths", "HackTheBox starting point"],
                        "daily_hours": 2.5},
}


# ─────────────────────────────────────────────────────────────────────────────
# Role aliases for normalisation
# ─────────────────────────────────────────────────────────────────────────────
_ROLE_ALIASES: dict[str, str] = {
    "sde": "software_engineer", "swe": "software_engineer",
    "software_development_engineer": "software_engineer",
    "software_developer": "software_engineer",
    "full_stack": "software_engineer", "full stack": "software_engineer",
    "ds": "data_scientist", "data scientist": "data_scientist",
    "ml_engineer": "data_scientist", "machine_learning_engineer": "data_scientist",
    "backend": "backend_developer", "backend_engineer": "backend_developer",
    "back_end_developer": "backend_developer",
    "devops_engineer": "devops", "sre": "devops",
    "platform_engineer": "devops", "cloud_engineer": "devops",
}


# ─────────────────────────────────────────────────────────────────────────────
# InterviewEngine
# ─────────────────────────────────────────────────────────────────────────────

class InterviewEngine:
    """
    Generates personalised interview preparation content for a specific
    resume + job description pair.

    Parameters
    ----------
    resume_data   : output of ResumeParser.parse()
    jd_data       : dict with text, required_skills, preferred_skills, keywords, job_title
    analysis_data : merged output from ATSScorer, SkillAnalyzer, etc. (optional)
    """

    def __init__(
        self,
        resume_data:   dict,
        jd_data:       dict,
        analysis_data: Optional[dict] = None,
    ) -> None:
        self.resume_data   = resume_data   or {}
        self.jd_data       = jd_data       or {}
        self.analysis_data = analysis_data or {}

        # Convenient section accessors
        self.sections        = self.resume_data.get("sections", {})
        self.resume_skills   = [s.lower() for s in self.sections.get("skills", [])]
        self.projects        = self.sections.get("projects", []) or []
        self.experience      = self.sections.get("experience", []) or []
        self.education       = self.sections.get("education", []) or []
        self.certifications  = self.sections.get("certifications", []) or []
        self.contact         = self.sections.get("contact", {}) or {}

        self.jd_skills_raw   = self.jd_data.get("required_skills", [])
        self.jd_skills       = [s.lower() for s in self.jd_skills_raw]
        self.jd_text_lower   = self.jd_data.get("text", "").lower()

        self.skill_result    = self.analysis_data.get("skill_result", {})
        self.ats_result      = self.analysis_data.get("ats_result", {})

    # ── Public: generate everything ───────────────────────────────────────────

    def generate_all(self) -> dict:
        """Run every generator and return the complete interview prep package."""
        role = self._detect_role()
        return {
            "technical_questions":  self.generate_technical_questions(),
            "hr_questions":         self.generate_hr_questions(),
            "project_viva":         self.generate_project_viva_questions(),
            "mock_test":            self.generate_mock_test(),
            "study_plans": {
                "7_day":  self.generate_study_plan(days=7),
                "15_day": self.generate_study_plan(days=15),
                "30_day": self.generate_study_plan(days=30),
            },
            "readiness":            self.calculate_interview_readiness_score(),
            "recruiter_simulation": self.generate_recruiter_simulation(),
            "coding_questions":     self.generate_coding_questions(role),
            "detected_role":        role,
        }

    # ── 1. Technical Questions ────────────────────────────────────────────────

    def generate_technical_questions(self) -> list[dict]:
        """
        Return technical questions for every skill on the resume.
        Skills that also appear in the JD are flagged as high-priority.
        """
        questions:     list[dict] = []
        seen:          set[str]   = set()

        jd_skill_set = set(self.jd_skills)

        # Skills with entries in the bank — full question set
        for skill in self.resume_skills:
            bank = _TECH_QUESTIONS.get(skill, [])
            is_jd = skill in jd_skill_set or any(skill in jd_s for jd_s in jd_skill_set)

            for entry in bank:
                q = entry["question"]
                if q in seen:
                    continue
                seen.add(q)
                questions.append({
                    "question":       q,
                    "skill":          skill.title(),
                    "difficulty":     entry.get("difficulty", "medium"),
                    "topic":          entry.get("topic", skill.title()),
                    "hint":           entry.get("hint", ""),
                    "follow_up":      entry.get("follow_up", ""),
                    "is_jd_priority": is_jd,
                    "type":           "technical",
                })

        # Skills NOT in the bank — generate 3 generic questions each
        unmatched = [s for s in self.resume_skills if s not in _TECH_QUESTIONS and len(s) > 2]
        for skill in unmatched[:6]:
            for gq in self._generic_tech_questions(skill):
                if gq["question"] not in seen:
                    seen.add(gq["question"])
                    questions.append(gq)

        # Sort: JD-priority first, then by difficulty (hard → easy for depth first)
        diff_rank = {"hard": 0, "medium": 1, "easy": 2}
        questions.sort(key=lambda q: (0 if q["is_jd_priority"] else 1, diff_rank.get(q["difficulty"], 1)))
        return questions

    def _generic_tech_questions(self, skill: str) -> list[dict]:
        name     = skill.title()
        is_jd    = skill in set(self.jd_skills)
        return [
            {"question": f"Explain the core concepts and architecture of {name}. How have you applied it in practice?",
             "skill": name, "difficulty": "easy", "topic": name,
             "hint": "Cover fundamentals and your most meaningful hands-on usage.",
             "follow_up": f"What limitations or trade-offs have you encountered with {name}?",
             "is_jd_priority": is_jd, "type": "technical"},
            {"question": f"What are common pitfalls or anti-patterns when working with {name}?",
             "skill": name, "difficulty": "medium", "topic": name,
             "hint": "Draw from personal experience or well-known community discussions.",
             "follow_up": f"How have you avoided or resolved these issues in a real project?",
             "is_jd_priority": is_jd, "type": "technical"},
            {"question": f"How would you debug a performance problem in a {name}-based system?",
             "skill": name, "difficulty": "hard", "topic": name,
             "hint": "Walk through profiling, bottleneck identification, and optimisation strategies.",
             "follow_up": f"What monitoring would you add to a {name} system in production?",
             "is_jd_priority": is_jd, "type": "technical"},
        ]

    # ── 2. HR / Behavioral Questions ─────────────────────────────────────────

    def generate_hr_questions(self) -> list[dict]:
        """
        Return the full HR question set, lightly personalised where possible,
        plus 4 role-specific situational questions.
        """
        result: list[dict] = []

        latest_exp     = self.experience[0] if self.experience else {}
        latest_title   = latest_exp.get("title",   "your previous role")
        latest_company = latest_exp.get("company", "your previous company")
        first_project  = self.projects[0].get("name", "your key project") if self.projects else None

        for q in _HR_QUESTIONS:
            text = q["question"]

            # Light personalisation for select questions
            if "most impactful project" in text.lower() and first_project:
                text = f"Walk me through {first_project} — what was your contribution and what was the measurable outcome?"
            if "your current position" in text.lower():
                text = text.replace("your current position", f"your {latest_title} role at {latest_company}")

            result.append({
                "question": text,
                "category": q.get("category", "behavioral"),
                "format":   q.get("format", "open"),
                "tip":      q.get("tip", "Use a specific, real example wherever possible."),
                "type":     "hr",
            })

        result.extend(self._generate_situational_questions())
        return result

    def _generate_situational_questions(self) -> list[dict]:
        role_title = self.jd_data.get("job_title", "this role")
        return [
            {"question": "You are mid-sprint and realise a key feature will miss the deadline. What do you do?",
             "category": "situational", "format": "STAR",
             "tip": "Communicate early, quantify the impact, and offer trade-off options.",
             "type": "hr"},
            {"question": "A production incident is causing data loss for 10% of users and you are on-call. Walk me through your response step by step.",
             "category": "situational", "format": "STAR",
             "tip": "Containment before root cause analysis. Communicate status updates constantly.",
             "type": "hr"},
            {"question": "Your manager asks you to skip writing tests to ship a feature faster. How do you respond?",
             "category": "situational", "format": "open",
             "tip": "Show pragmatism AND principle — propose a middle ground (e.g., critical path tests only).",
             "type": "hr"},
            {"question": f"It's your first week as {role_title}. What do you do to ramp up and contribute quickly?",
             "category": "situational", "format": "open",
             "tip": "Show curiosity, structured onboarding plan, and relationship-building strategy.",
             "type": "hr"},
        ]

    # ── 3. Project Viva Questions ─────────────────────────────────────────────

    def generate_project_viva_questions(self) -> list[dict]:
        """
        Deep-dive questions for each project in the resume.
        All questions reference actual project names and technologies.
        """
        if not self.projects:
            return [{
                "project": "No Projects Found",
                "technologies": [],
                "questions": [{
                    "question": "Your resume does not list projects. Describe the most technically challenging work you have done.",
                    "category": "general", "difficulty": "medium",
                }],
                "tip": "Add at least 2 projects with technology stacks and GitHub links.",
            }]

        _ALTERNATIVES: dict[str, str] = {
            "flask": "Django or FastAPI", "django": "Flask or FastAPI",
            "fastapi": "Flask or Django", "react": "Vue or Angular",
            "vue": "React or Angular", "angular": "React or Vue",
            "mongodb": "PostgreSQL", "postgresql": "MongoDB or MySQL",
            "mysql": "PostgreSQL", "docker": "Podman or containerd",
            "kubernetes": "Docker Swarm or Nomad", "aws": "Azure or GCP",
            "redis": "Memcached or DragonflyDB", "pytorch": "TensorFlow",
            "tensorflow": "PyTorch", "node.js": "Deno or Bun",
        }

        result: list[dict] = []
        for project in self.projects:
            proj_name   = project.get("name", "your project")
            technologies = project.get("technologies", [])
            primary_tech = technologies[0] if technologies else "your chosen stack"
            alt_tech     = _ALTERNATIVES.get(primary_tech.lower(), "alternative tools")

            questions: list[dict] = []
            for tmpl in _VIVA_TEMPLATES:
                q_text = (
                    tmpl["template"]
                    .replace("{project_name}", proj_name)
                    .replace("{technology}",   primary_tech)
                    .replace("{alternative}",  alt_tech)
                )
                questions.append({
                    "question":   q_text,
                    "category":   tmpl["category"],
                    "difficulty": tmpl["difficulty"],
                })

            # Add one targeted technical question per technology used
            for tech in technologies[:3]:
                bank = _TECH_QUESTIONS.get(tech.lower(), [])
                if bank:
                    entry = bank[0]
                    questions.append({
                        "question":   f"In the context of {proj_name}: {entry['question']}",
                        "category":   "technology_deep_dive",
                        "difficulty": entry.get("difficulty", "medium"),
                    })

            result.append({
                "project":      proj_name,
                "technologies": technologies,
                "description":  project.get("description", "")[:200],
                "questions":    questions,
            })

        return result

    # ── 4. Mock Test ──────────────────────────────────────────────────────────

    def generate_mock_test(self) -> dict:
        """
        Return MCQs and scenario questions at easy / medium / hard levels,
        filtered to the candidate's skill set where possible.
        """
        all_mcqs: list[dict] = []

        for skill in self.resume_skills:
            if skill in _MCQ_BANK:
                for mcq in _MCQ_BANK[skill]:
                    all_mcqs.append({**mcq, "skill": skill.title()})

        # Pad with all bank questions if fewer than 8 total
        if len(all_mcqs) < 8:
            for skill, mcqs in _MCQ_BANK.items():
                for mcq in mcqs:
                    if mcq not in all_mcqs:
                        all_mcqs.append({**mcq, "skill": skill.title()})

        easy   = [q for q in all_mcqs if q.get("difficulty") == "easy"]
        medium = [q for q in all_mcqs if q.get("difficulty") == "medium"]
        hard   = [q for q in all_mcqs if q.get("difficulty") == "hard"]

        return {
            "easy": {
                "mcqs":           easy[:5],
                "scenarios":      self._scenario_questions("easy"),
                "time_limit":     "20 minutes",
                "total_questions": len(easy[:5]) + len(self._scenario_questions("easy")),
            },
            "medium": {
                "mcqs":           medium[:8],
                "scenarios":      self._scenario_questions("medium"),
                "time_limit":     "40 minutes",
                "total_questions": len(medium[:8]) + len(self._scenario_questions("medium")),
            },
            "hard": {
                "mcqs":           hard[:5],
                "scenarios":      self._scenario_questions("hard"),
                "time_limit":     "60 minutes",
                "total_questions": len(hard[:5]) + len(self._scenario_questions("hard")),
            },
            "instructions": (
                "Answer MCQs individually. For scenario questions, write your approach in prose or "
                "pseudocode before jumping to code. Strictly time yourself."
            ),
        }

    def _scenario_questions(self, difficulty: str) -> list[dict]:
        jd_title  = self.jd_data.get("job_title", "software engineer")
        scenarios: list[dict] = []

        if difficulty == "easy":
            if self.projects:
                proj = self.projects[0].get("name", "a web application")
                scenarios.append({
                    "question": f"Describe how you would add OAuth2 authentication to {proj}.",
                    "type": "design", "difficulty": "easy", "time_limit": "10 min",
                    "evaluation": "Checks basic security awareness and third-party integration knowledge.",
                })
            scenarios.append({
                "question": "A function works correctly in tests but fails in production with the same input. What do you investigate?",
                "type": "debugging", "difficulty": "easy", "time_limit": "10 min",
                "evaluation": "Environment differences, state, race conditions, logging gaps.",
            })

        elif difficulty == "medium":
            scenarios.append({
                "question": "Design the data model for a multi-tenant SaaS application. How do you enforce tenant isolation?",
                "type": "system_design", "difficulty": "medium", "time_limit": "20 min",
                "evaluation": "Schema-per-tenant vs. shared-schema, row-level security, indexing strategy.",
            })
            if "machine learning" in self.resume_skills or "data science" in self.resume_skills:
                scenarios.append({
                    "question": "Your model has 95% accuracy in testing but underperforms in production. Diagnose the root cause.",
                    "type": "ml_debugging", "difficulty": "medium", "time_limit": "15 min",
                    "evaluation": "Data leakage, distribution shift, overfitting, metric mismatch.",
                })

        elif difficulty == "hard":
            scenarios.append({
                "question": (
                    f"Design a backend system for a {jd_title} role that serves 100,000 concurrent users "
                    f"with < 100ms p99 latency. Include architecture, scaling, and trade-offs."
                ),
                "type": "system_design", "difficulty": "hard", "time_limit": "35 min",
                "evaluation": "Load balancing, horizontal scaling, caching, DB sharding, CAP theorem trade-offs.",
            })

        return scenarios

    # ── 5. Study Plan ─────────────────────────────────────────────────────────

    def generate_study_plan(self, days: int = 30) -> list[dict]:
        """
        Return a day-by-day personalised study plan targeting skill gaps.
        Supported values for `days`: 7, 15, 30.
        """
        if days not in (7, 15, 30):
            days = 30

        missing   = self._get_missing_skills()
        prioritised = self._prioritise_for_study(missing)

        if days == 7:
            return self._plan_7(prioritised)
        if days == 15:
            return self._plan_15(prioritised)
        return self._plan_30(prioritised)

    def _prioritise_for_study(self, missing: list[str]) -> list[str]:
        jd_req_lower = {s.lower() for s in self.jd_data.get("required_skills", [])}
        high   = [s for s in missing if s.lower() in jd_req_lower]
        medium = [s for s in missing if s.lower() not in jd_req_lower]
        # Also append foundational skills if the list is very short
        defaults = ["data structures", "system design", "sql"]
        for d in defaults:
            if d not in [s.lower() for s in high + medium]:
                medium.append(d)
        return high + medium

    def _plan_7(self, skills: list[str]) -> list[dict]:
        day_themes = [
            (skills[0] if skills else "Core Skill",      "Critical Skill Sprint"),
            (skills[1] if len(skills) > 1 else "System Design", "Conceptual Depth"),
            ("Coding Practice",                           "Algorithm & Problem Solving"),
            (skills[2] if len(skills) > 2 else "SQL",    "Secondary Skill Focus"),
            ("Project / Portfolio",                       "Build & Apply"),
            ("Full Mock Interview",                       "Simulated Interview"),
            ("Revision & Confidence",                     "Light Review + Rest"),
        ]
        plan = []
        for i, (skill, theme) in enumerate(day_themes, start=1):
            res = self._resources_for(skill)
            plan.append({
                "day":         i,
                "theme":       theme,
                "focus_skill": skill,
                "tasks": [
                    {"time": "Morning (1.5h)",   "activity": f"Study: {skill.title()}", "resource": res["free"][0]},
                    {"time": "Afternoon (1.5h)", "activity": "Hands-on practice",       "resource": res["practice"][0]},
                    {"time": "Evening (30 min)", "activity": "Active recall + notes",   "resource": "Anki / personal notes"},
                ],
                "daily_goal": f"Confident explanation of {skill.title()} core concepts.",
                "tip": self._day_tip(i, 7),
            })
        return plan

    def _plan_15(self, skills: list[str]) -> list[dict]:
        phases = [
            ("Foundation",       list(range(1, 6)),   skills[:3] or ["Python", "DSA", "SQL"]),
            ("Technical Depth",  list(range(6, 11)),  skills[3:6] or ["System Design", "Docker"]),
            ("Project Focus",    list(range(11, 14)), skills[:2] or ["React", "APIs"]),
            ("Interview Prep",   list(range(14, 16)), ["Behavioral", "Mock interviews"]),
        ]
        plan = []
        for phase_name, day_range, phase_skills in phases:
            for day_num in day_range:
                skill = phase_skills[(day_num - day_range[0]) % max(1, len(phase_skills))]
                res   = self._resources_for(skill)
                plan.append({
                    "day":         day_num,
                    "phase":       phase_name,
                    "theme":       f"{phase_name} — {skill.title()}",
                    "focus_skill": skill,
                    "tasks": [
                        {"time": "Morning (2h)",     "activity": f"Study {skill.title()}",   "resource": res["free"][0]},
                        {"time": "Afternoon (2h)",   "activity": "Build or solve problems",  "resource": res["practice"][0]},
                        {"time": "Evening (45 min)", "activity": "Review + write 3 bullets", "resource": "Personal notebook"},
                    ],
                    "daily_goal": f"1 tutorial chapter + 2 practice problems on {skill}.",
                    "tip": self._day_tip(day_num, 15),
                })
        return plan[:15]

    def _plan_30(self, skills: list[str]) -> list[dict]:
        weeks = [
            ("Week 1 — Foundation",    list(range(1, 8)),   skills[:4] or ["Python", "DSA", "SQL", "Git"]),
            ("Week 2 — Depth",         list(range(8, 15)),  skills[4:8] or ["System Design", "Docker", "Cloud"]),
            ("Week 3 — Projects",      list(range(15, 22)), (skills[:3] or ["APIs"]) + ["Portfolio work"]),
            ("Week 4 — Interview Prep",list(range(22, 31)), ["Mock interviews", "System design", "Behavioral", "Review"]),
        ]
        plan = []
        for week_label, day_range, week_skills in weeks:
            for day_num in day_range:
                skill = week_skills[(day_num - day_range[0]) % max(1, len(week_skills))]
                res   = self._resources_for(skill)
                plan.append({
                    "day":         day_num,
                    "week":        week_label,
                    "theme":       f"{skill.title()}",
                    "focus_skill": skill,
                    "tasks": [
                        {"time": "Morning (2h)",   "activity": f"Study {skill.title()}",  "resource": res["free"][0]},
                        {"time": "Afternoon (2h)", "activity": "Practice / project work", "resource": res["practice"][0]},
                        {"time": "Evening (1h)",   "activity": "Mock Q&A + notes",        "resource": "Self-test"},
                    ],
                    "daily_goal": f"Measurable progress on {skill} (track via GitHub or journal).",
                    "resources":  res,
                    "tip":        self._day_tip(day_num, 30),
                })
        return plan[:30]

    def _resources_for(self, skill: str) -> dict:
        skill_lower = skill.lower()
        for key, val in _STUDY_RESOURCES.items():
            if key in skill_lower or skill_lower in key:
                return val
        return {
            "free":     ["Official documentation", "YouTube tutorials"],
            "paid":     ["Udemy course", "Coursera specialisation"],
            "practice": ["LeetCode", "HackerRank"],
        }

    @staticmethod
    def _day_tip(day: int, total: int) -> str:
        early = [
            "Set a specific, measurable goal before each session.",
            "Code along — reading without typing is passive learning.",
            "After each topic: write a 3-bullet summary from memory (active recall).",
            "Use the Pomodoro technique: 25 min focused, 5 min break.",
        ]
        mid = [
            "Problems should be slightly harder than your comfort zone.",
            "Briefly review last week's material before adding new content.",
            "Build something small using the skill — even 50 lines of code counts.",
        ]
        late = [
            "Timed mock interviews beat all other prep at this stage.",
            "Prepare a 2-minute verbal explanation of each topic.",
            "Adequate sleep significantly improves recall — don't sacrifice it.",
            "Explain your thinking out loud while solving — mirror interview conditions.",
        ]
        p = day / total
        pool = early if p < 0.33 else (mid if p < 0.67 else late)
        return pool[(day - 1) % len(pool)]

    # ── 6. Interview Readiness Score ──────────────────────────────────────────

    def calculate_interview_readiness_score(self) -> dict:
        """
        Composite readiness score (0–100) from ATS score, skill match,
        experience depth, and project quality.
        """
        ats_score  = float(self.ats_result.get("total_score",   50.0))
        skill_pct  = float(self.skill_result.get("match_percentage", 50.0))

        # Experience: count entries that have non-trivial descriptions
        exp_rich   = sum(1 for e in self.experience if len(e.get("description", "")) > 50)
        exp_score  = min(100.0, exp_rich * 25.0 + (10.0 if self.experience else 0.0))

        # Projects: count entries that have both technologies and a description
        proj_rich  = sum(
            1 for p in self.projects
            if p.get("technologies") and len(p.get("description", "")) > 20
        )
        proj_score = min(100.0, proj_rich * 30.0 + (10.0 if self.projects else 0.0))

        # Cert bonus (capped at 10)
        cert_bonus = min(10.0, len(self.certifications) * 3.5)

        readiness  = (
            ats_score  * 0.35
            + skill_pct  * 0.30
            + exp_score  * 0.20
            + proj_score * 0.15
        ) + cert_bonus
        readiness  = round(min(100.0, readiness), 1)

        # Confidence discount if resume text is very sparse
        wc              = self.resume_data.get("word_count", 0)
        data_confidence = 1.0 if wc >= 300 else max(0.5, wc / 300)
        confidence      = round(readiness * data_confidence, 1)

        # Logistic hiring probability centred at readiness=65 → 50%
        hire_prob = round(100.0 / (1.0 + math.exp(-0.10 * (readiness - 65.0))), 1)

        missing = self._get_missing_skills()

        return {
            "readiness_score":    readiness,
            "confidence_score":   confidence,
            "hiring_probability": hire_prob,
            "breakdown": {
                "ats_score":        round(ats_score, 1),
                "skill_match":      round(skill_pct, 1),
                "experience_depth": round(exp_score, 1),
                "project_quality":  round(proj_score, 1),
                "cert_bonus":       round(cert_bonus, 1),
            },
            "interpretation":   self._interpret_readiness(readiness),
            "top_gaps":         missing[:5],
            "strong_areas":     self._strong_areas(),
            "next_steps":       self._readiness_next_steps(readiness, missing),
        }

    @staticmethod
    def _interpret_readiness(score: float) -> str:
        if score >= 85:
            return "Excellent — you are a strong candidate. Focus on polishing communication and STAR examples."
        if score >= 70:
            return "Good — you meet most requirements. Address the top 2–3 skill gaps before applying."
        if score >= 55:
            return "Moderate — relevant experience present but meaningful gaps exist. Invest 2–3 weeks in preparation."
        if score >= 40:
            return "Below average — significant skill gaps. A focused 4–6 week study plan is recommended."
        return "Needs development — this role may be a stretch right now. Build foundational skills first."

    def _strong_areas(self) -> list[str]:
        section_scores = self.ats_result.get("section_scores", {})
        return [
            s.title() for s, v in section_scores.items()
            if isinstance(v, (int, float)) and v >= 70
        ]

    def _readiness_next_steps(self, score: float, missing: list[str]) -> list[str]:
        steps: list[str] = []
        if missing:
            steps.append(f"Learn {missing[0].title()} — it is listed as required for this role.")
        if len(missing) > 1:
            steps.append(f"Study {missing[1].title()} next — prioritise based on JD requirements.")
        if score < 70:
            steps.append("Complete 2–3 timed mock interviews before applying.")
        if not self.projects:
            steps.append("Add at least 2 projects to your resume with GitHub links and tech stacks.")
        if score >= 70:
            steps.append("Apply now. Prepare 5 STAR stories and 3 thoughtful questions for the interviewer.")
        return steps

    # ── 7. Recruiter Simulation ───────────────────────────────────────────────

    def generate_recruiter_simulation(self) -> dict:
        """
        Simulate a 30–45 minute recruiter phone screen based on the resume.
        """
        name        = self.contact.get("name", "Candidate")
        first_name  = (name.split()[0] if name else "there") or "there"
        jd_title    = self.jd_data.get("job_title", "Software Engineer")
        latest_exp  = self.experience[0] if self.experience else {}
        l_title     = latest_exp.get("title",   "your most recent role")
        l_company   = latest_exp.get("company", "your previous company")

        opening = [
            f"Hi {first_name}, thanks for taking the time! I'm a recruiter. Can you start by telling me about yourself and your background?",
            f"Great — I can see you've worked as {l_title} at {l_company}. What's driving you to explore new opportunities?",
            f"What do you know about our company and the {jd_title} role you applied for?",
        ]

        return {
            "candidate_name":  name,
            "role":            jd_title,
            "opening":         opening,
            "resume_review":   self._recruiter_resume_questions(l_title, l_company),
            "tech_screening":  self._recruiter_tech_screen(),
            "culture_fit": [
                "How do you prefer to give and receive feedback?",
                "What does an ideal engineering team environment look like for you?",
                "How do you balance moving fast with writing maintainable code?",
                "Tell me about a time you pushed back on a requirement you thought was wrong.",
            ],
            "red_flags":       self._recruiter_red_flags(),
            "closing": [
                "Do you have any questions for me about the role, team, or company?",
                "What is your current notice period and your ideal start date?",
                "Are you interviewing elsewhere? What is your decision timeline?",
            ],
            "total_duration": "30–45 minutes",
            "tip": (
                "Research the company's recent news, products, and engineering blog. "
                "Prepare a 90-second intro and 3 thoughtful questions. "
                "Keep answers focused — recruiters rarely have deep technical context."
            ),
        }

    def _recruiter_resume_questions(self, title: str, company: str) -> list[str]:
        qs = [
            f"I see you were a {title} at {company}. What were your core day-to-day responsibilities?",
            f"What was your biggest win at {company}? Can you quantify the impact?",
        ]
        if self.projects:
            proj = self.projects[0]
            pname = proj.get("name", "the project listed on your resume")
            techs = proj.get("technologies", [])
            tstr  = techs[0] if techs else "your tech stack"
            qs.append(f"Tell me about {pname} — what did you build, and why did you choose {tstr}?")
        else:
            qs.append("I notice there are no personal projects listed. Can you tell me about any side projects or open-source work?")
        if self.certifications:
            qs.append(f"You hold {self.certifications[0]}. How has that certification influenced your practical work?")
        return qs

    def _recruiter_tech_screen(self) -> list[dict]:
        result: list[dict] = []
        matched = [s for s in self.jd_skills if s in self.resume_skills][:3]
        for skill in matched:
            bank = _TECH_QUESTIONS.get(skill)
            if bank:
                entry = bank[0]
                result.append({
                    "question":   entry["question"],
                    "skill":      skill.title(),
                    "follow_ups": [entry.get("follow_up", "Can you walk me through a concrete example?")],
                    "why":        f"Verifying hands-on {skill.title()} experience as listed on the resume.",
                })
        if not result:
            result.append({
                "question":   "Walk me through the most technically complex problem you've solved recently.",
                "skill":      "General",
                "follow_ups": ["What alternatives did you consider?", "What would you do differently now?"],
                "why":        "Assessing technical depth and problem-solving communication.",
            })
        return result

    def _recruiter_red_flags(self) -> list[dict]:
        flags: list[dict] = []

        if not self.experience:
            flags.append({
                "flag":     "No formal work experience detected",
                "question": "I notice your resume doesn't list formal employment. Can you walk me through your background and any relevant work, internships, or freelance projects?",
                "severity": "high",
            })

        ats_score = float(self.ats_result.get("total_score", 100))
        if ats_score < 50:
            flags.append({
                "flag":     "Low keyword/skill match with this role",
                "question": "Looking at your background relative to this position — where do you feel you're strongest, and where might there be a learning curve?",
                "severity": "medium",
            })

        missing_req = [s for s in self.jd_skills if s not in self.resume_skills][:3]
        for skill in missing_req:
            flags.append({
                "flag":     f"Required skill '{skill.title()}' not visible on resume",
                "question": f"This role requires strong {skill.title()} experience, which I didn't see explicitly on your resume. What is your level of hands-on experience with it?",
                "severity": "high",
            })

        if self.analysis_data.get("stuffing_result", {}).get("detected"):
            kws = self.analysis_data["stuffing_result"].get("stuffed_words", [])[:2]
            kw_str = ", ".join(kws) if kws else "certain keywords"
            flags.append({
                "flag":     "Possible keyword overuse detected",
                "question": f"I noticed {kw_str} appear quite often on your resume. Can you tell me about your specific hands-on experience with each?",
                "severity": "medium",
            })

        if not (self.contact.get("email") or self.contact.get("phone")):
            flags.append({
                "flag":     "No contact information found",
                "question": "I wasn't able to find contact details on the resume — can you confirm the best way to reach you?",
                "severity": "low",
            })

        return flags

    # ── 8. Coding Questions by Role ───────────────────────────────────────────

    def generate_coding_questions(self, role: str = "software_engineer") -> list[dict]:
        """
        Return curated coding questions for the target role, supplemented
        with implementation questions extracted from the tech question bank.
        """
        role_key = role.lower().replace(" ", "_").replace("-", "_")
        role_key = _ROLE_ALIASES.get(role_key, role_key)

        questions = list(_CODING_QUESTIONS.get(role_key, _CODING_QUESTIONS["software_engineer"]))

        # Pull implementation questions from the tech bank for skills on the resume
        _IMPL_KEYWORDS = {"implement", "write", "code", "build", "create", "design"}
        for skill in self.resume_skills:
            for entry in _TECH_QUESTIONS.get(skill, []):
                q_lower = entry["question"].lower()
                if any(kw in q_lower for kw in _IMPL_KEYWORDS):
                    questions.append({
                        "type":       skill.title(),
                        "difficulty": entry["difficulty"],
                        "topic":      entry["topic"],
                        "time_limit": "25 min",
                        "question":   entry["question"],
                        "hint":       entry.get("hint", ""),
                        "complexity": "Varies",
                    })

        diff_rank = {"easy": 0, "medium": 1, "hard": 2}
        questions.sort(key=lambda q: diff_rank.get(q.get("difficulty", "medium"), 1))
        return questions

    # ── Private helpers ───────────────────────────────────────────────────────

    def _get_missing_skills(self) -> list[str]:
        """JD required skills absent from the resume."""
        cached = self.skill_result.get("missing_skills")
        if cached:
            return cached
        return [s for s in self.jd_skills if s not in self.resume_skills]

    def _detect_role(self) -> str:
        """Infer target role from JD title and required skills."""
        title = self.jd_data.get("job_title", "").lower()
        skills_blob = " ".join(self.jd_skills)

        if any(t in title for t in ["data scientist", "ml engineer", "machine learning", "ai engineer"]):
            return "data_scientist"
        if any(t in title for t in ["devops", "sre", "platform engineer", "infrastructure", "cloud engineer"]):
            return "devops"
        if any(t in title for t in ["backend", "back end", "back-end", "server-side"]):
            return "backend_developer"
        if "data" in skills_blob and "pandas" in skills_blob:
            return "data_scientist"
        if "docker" in skills_blob and "kubernetes" in skills_blob:
            return "devops"
        return "software_engineer"
