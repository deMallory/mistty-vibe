<!-- RULE START: PHP-ERR-001 -->
## Rule PHP-ERR-001

**Domain**: languages
**Category**: CAT-CODE-LANG-PHP-001
**Severity**: High
**Scope**: Entity
**Mandatory**: false

### Trigger
When a function or method receives input that could be invalid, or when a precondition must hold for the function to work correctly -- and the code returns a default value or continues silently instead of throwing.

### Statement
Validate preconditions at the start of the function. Throw a specific, meaningful exception immediately on failure. Never return null, false, or a default value to signal an error that should halt execution.

### Violation
```php
public function getDiscount(int $orderId): float
{
    $order = $this->orderRepository->getById($orderId);
    if ($order === null) {
        return 0.0; // silently returns default -- caller never knows order was missing
    }
    return $this->calculateDiscount($order);
}
```

### Pass
```php
public function getDiscount(int $orderId): float
{
    try {
        $order = $this->orderRepository->getById($orderId);
    } catch (NoSuchEntityException $e) {
        throw new NoSuchEntityException(
            __('Cannot calculate discount: order %1 does not exist.', $orderId),
            $e
        );
    }
    return $this->calculateDiscount($order);
}
```

### Enforcement
Code review.

### Rationale
Silent failures mask bugs and make debugging extremely difficult. A `return 0.0` on missing order produces a valid-looking discount of zero -- the bug is invisible until someone audits the final numbers. Early, explicit failures surface problems immediately.

Related rules: CLEAN-ERR-001, PHP-TRY-001.

<!-- RULE END: PHP-ERR-001 -->
---

<!-- RULE START: PHP-ERR-002 -->
## Rule PHP-ERR-002

**Domain**: languages
**Category**: CAT-CODE-LANG-PHP-001
**Severity**: Medium
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing error handling for code that runs in different execution contexts (user-facing storefront, REST API, GraphQL, admin panel, CLI, background job/consumer).

### Statement
Error responses must match the execution context. User-facing code returns friendly messages and logs technical details. API code returns structured error responses with HTTP status codes. Background jobs log errors and implement retry/escalation logic. Stack traces and internal details are never exposed to callers.

### Violation
```php
// In a REST API endpoint -- leaks internal details to caller
catch (\Throwable $e) {
    echo $e->getTraceAsString(); // stack trace to API consumer
    return ['error' => $e->getMessage()]; // internal exception message exposed
}
```

### Pass
```php
// In a REST API endpoint -- logs internally, returns safe message
catch (\Throwable $e) {
    $this->logger->error($e->getMessage(), [
        'exception' => $e,
        'request'   => $this->getRequest()->getParams(),
    ]);
    throw new LocalizedException(__('Unable to process request.'));
}
```

### Enforcement
SEC-DATA-MASK-001 (error responses must not expose internals) catches debug info in responses. Code review.

### Rationale
Different contexts require different error handling strategies. A stack trace shown to users is both a security risk (exposes file paths, class names, SQL) and poor UX. Internal details belong in logs, not in responses.

<!-- RULE END: PHP-ERR-002 -->
---

<!-- RULE START: PHP-TRY-001 -->
## Rule PHP-TRY-001

**Domain**: languages
**Category**: CAT-CODE-LANG-PHP-001
**Severity**: High
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing a try-catch block in any PHP file.

### Statement
Catch `\Throwable` (not `\Exception`). Always log the error with context before re-throwing or handling. Never swallow exceptions silently.

### Violation
```php
try {
    $this->processOrder($order);
} catch (\Exception $e) {
    // Catches only Exception -- misses TypeError, Error, etc.
    throw $e;
    // No logging -- error is untraceable in production
}
```

### Pass
```php
try {
    $this->processOrder($order);
} catch (\Throwable $e) {
    $this->logger->error($e->getMessage(), [
        'exception' => $e,
        'order_id'  => $order->getEntityId(),
    ]);
    throw $e;
}
```

### Enforcement
PHPMD (ENF-POST-007) flags empty catch blocks.

### Rationale
`\Throwable` catches both exceptions and errors (TypeError, ArgumentCountError, etc.). Logging ensures issues are traceable in production -- a re-thrown exception without logging is invisible if an outer catch swallows it.

<!-- RULE END: PHP-TRY-001 -->
---

<!-- RULE START: PHP-TYPE-001 -->
## Rule PHP-TYPE-001

**Domain**: languages
**Category**: CAT-CODE-LANG-PHP-001
**Severity**: Low
**Scope**: Entity
**Mandatory**: false

### Trigger
When a variable is assigned from a method call where the return type is not inferrable by static analysis tools (e.g., repository `getById()` returns an interface type that PHPStan reports as `mixed`, or a factory method with no return type declaration).

### Statement
Add `/** @var Type $variable */` inline annotation when the type cannot be inferred by static analysis. This eliminates PHPStan mixed-type errors and enables IDE autocompletion.

### Violation
```php
$order = $this->orderRepository->getById($orderId);
// PHPStan: Cannot call method getStatus() on mixed.
$status = $order->getStatus();
```

### Pass
```php
/** @var OrderInterface $order */
$order = $this->orderRepository->getById($orderId);
$status = $order->getStatus(); // PHPStan: OK -- type is known
```

### Enforcement
PHPStan level 8 (ENF-POST-007) catches mixed/unknown type errors. If a PHPStan error exists on a variable access, add the docblock.

### Rationale
Inline type annotations are self-documenting and eliminate entire categories of PHPStan errors without adding runtime type checks.

<!-- RULE END: PHP-TYPE-001 -->
---

<!-- RULE START: PY-ASYNC-001 -->
## Rule PY-ASYNC-001

**Domain**: languages
**Category**: CAT-CODE-LANG-PYTHON-001
**Severity**: Critical
**Scope**: Component
**Mandatory**: false

### Trigger
Calling a sync I/O function (requests.get, neo4j.Session.run, open(), subprocess.run) inside an async def function, or using a sync DB driver in an async call chain.

### Statement
Async call chains must use async I/O end-to-end. A sync I/O call inside an async function blocks the event loop, defeating the purpose of async and violating PERF-IO-001.

### Violation
```python
async def handle_query(request: QueryRequest) -> QueryResponse:
    # neo4j.Session.run() is sync -- blocks the event loop
    session = driver.session()
    result = session.run("MATCH (r:Rule) RETURN r")
    ...
```

### Pass
```python
async def handle_query(request: QueryRequest) -> QueryResponse:
    # neo4j.AsyncSession.run() is async -- does not block
    async with driver.async_session() as session:
        result = await session.run("MATCH (r:Rule) RETURN r")
    ...
```

### Enforcement
ruff rule ASYNC100 (blocking-http-call-in-async-function). Code review for sync DB driver usage inside async functions.

### Rationale
A single sync call in an async chain blocks the entire event loop thread. In a FastAPI server handling concurrent requests, one sync Neo4j call blocks all other requests until it completes. The Neo4j Python driver provides both sync and async sessions -- always use AsyncSession in async code.

<!-- RULE END: PY-ASYNC-001 -->
---

<!-- RULE START: PY-IMPORT-001 -->
## Rule PY-IMPORT-001

**Domain**: languages
**Category**: CAT-CODE-LANG-PYTHON-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
Any import that would fail at module load time, or any `TYPE_CHECKING`-guarded import used at runtime (not just for annotations).

### Statement
Circular imports are forbidden. If module A imports from module B and module B imports from module A, extract shared types into a third module that both import from. `TYPE_CHECKING`-guarded imports may be used for annotation-only imports but must never be used at runtime.

### Violation
```python
# graph/db.py
from retrieval.pipeline import PipelineConfig  # imports from retrieval

# retrieval/pipeline.py
from graph.db import GraphConnection  # imports from graph -- circular
```

### Pass
```python
# graph/schema.py -- shared types
class PipelineConfig(BaseModel): ...
class GraphConnection: ...

# graph/db.py
from graph.schema import GraphConnection

# retrieval/pipeline.py
from graph.schema import PipelineConfig
```

### Enforcement
Python raises `ImportError` on circular imports at module load time. ruff rule TID252 (banned-module-level-imports). Integration tests catch load-time failures.

### Rationale
Circular imports cause `ImportError` at module load, produce `None` references to partially-loaded modules, and indicate that the module boundary is wrong. Extracting shared types to a common module fixes the dependency direction.

Related rules: CLEAN-COUPLING-002, DRY-TYPE-001.

<!-- RULE END: PY-IMPORT-001 -->
---

<!-- RULE START: PY-PROTO-001 -->
## Rule PY-PROTO-001

**Domain**: languages
**Category**: CAT-CODE-LANG-PYTHON-001
**Severity**: Medium
**Scope**: Component
**Mandatory**: false

### Trigger
Abstract base class used solely to define an interface (all methods abstract, no concrete implementation).

### Statement
Pure interfaces (no implementation) must use `typing.Protocol`, not `abc.ABC`. Protocol enables structural subtyping -- a class satisfies the interface by having the right methods, without inheriting from the protocol. ABC is appropriate when the base class provides shared implementation (template method pattern).

### Violation
```python
from abc import ABC, abstractmethod

class VectorStore(ABC):
    @abstractmethod
    def search(self, vector: list[float], k: int) -> list[ScoredResult]:
        ...
```

### Pass
```python
from typing import Protocol

class VectorStore(Protocol):
    def search(self, vector: list[float], k: int) -> list[ScoredResult]:
        ...
```

### Enforcement
Code review. mypy verifies Protocol conformance at type-check time.

### Rationale
Protocol enables structural subtyping. The hnswlib-to-Qdrant swap in `embeddings.py` (Section 3.5 of the RAG handbook) is exactly this pattern: the pipeline depends on the Protocol shape, not a class hierarchy. The hnswlib implementation and the future Qdrant implementation both satisfy `VectorStore` without inheriting from it. This supports ARCH-COMP-001 (composition over inheritance).

<!-- RULE END: PY-PROTO-001 -->
---

<!-- RULE START: PY-PYDANTIC-001 -->
## Rule PY-PYDANTIC-001

**Domain**: languages
**Category**: CAT-CODE-LANG-PYTHON-001
**Severity**: High
**Scope**: Entity
**Mandatory**: false

### Trigger
Data crossing a trust boundary (HTTP request, JSON file, DB result mapping, CLI input) without Pydantic model validation.

### Statement
All data entering the system from external sources must be validated through a Pydantic model before use. Direct dictionary access on unvalidated external data is forbidden.

### Violation
```python
data = json.loads(request.body)
rule_id = data["rule_id"]       # KeyError if missing, no type validation
domain = data["domain"]         # could be any type
```

### Pass
```python
payload = QueryRequest.model_validate_json(request.body)
rule_id = payload.rule_id       # validated str, guaranteed present
domain = payload.domain         # validated against allowed values
```

### Enforcement
Code review. mypy with pydantic plugin catches unvalidated dict access patterns. FastAPI enforces this automatically for endpoint parameters.

### Rationale
Unvalidated external data is the root cause of injection attacks, type errors at runtime, and missing-key crashes in production. Pydantic validation at the boundary means all downstream code can trust the types and presence of fields. This complements ENF-SEC-001 (input validation at trust boundaries).

<!-- RULE END: PY-PYDANTIC-001 -->
