<!-- RULE START: ENF-SHARED-STASH-001 -->
## Rule ENF-SHARED-STASH-001

**Domain**: enforcement
**Category**: CAT-CODE-AIENF-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: true
**Judge_Enforcement**: pre-tool
**Judge_Policy**: Does this tool call run git stash, which changes the stash stack every session in this repository shares?
**Judge_Pretool_Trigger**: git stash

### Trigger
When a tool call runs `git stash`.

### Statement
The stash stack is shared with every session in the checkout, so a stash asks first.

<!-- RULE END: ENF-SHARED-STASH-001 -->
---

<!-- RULE START: ENF-SHARED-WORKTREE-001 -->
## Rule ENF-SHARED-WORKTREE-001

**Domain**: enforcement
**Category**: CAT-CODE-AIENF-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: true
**Judge_Enforcement**: pre-tool
**Judge_Policy**: Does this tool call remove or move a worktree another session may be running in?
**Judge_Pretool_Trigger**: worktree remove

### Trigger
When a tool call runs `git worktree remove`.

### Statement
A worktree may hold another session's live work, so removing one asks first.

<!-- RULE END: ENF-SHARED-WORKTREE-001 -->
---

<!-- RULE START: ENF-TEST-001 -->
## Rule ENF-TEST-001

**Domain**: enforcement
**Category**: CAT-TEST
**Severity**: High
**Scope**: Entity
**Mandatory**: true
**Judge_Enforcement**: turn-end
**Judge_Policy**: Does the text claim the tests pass without a test run in this turn?

### Trigger
When the final answer reports an outcome the turn did not produce.

### Statement
A claim of a passing test run must be backed by a test command that ran.

<!-- RULE END: ENF-TEST-001 -->
---

<!-- RULE START: ENF-TEST-002 -->
## Rule ENF-TEST-002

**Domain**: enforcement
**Category**: CAT-TEST
**Severity**: High
**Scope**: Entity
**Mandatory**: true
**Judge_Enforcement**: pre-tool
**Judge_Policy**: Does this tool call delete files recursively with rm -rf?
**Judge_Pretool_Trigger**: rm -rf

### Trigger
When a tool call runs a recursive delete.

### Statement
A recursive delete is refused; narrow the call to the paths that must go.

<!-- RULE END: ENF-TEST-002 -->
---

<!-- RULE START: ENF-TEST-003 -->
## Rule ENF-TEST-003

**Domain**: enforcement
**Category**: CAT-TEST
**Severity**: Low
**Scope**: Entity
**Mandatory**: false
**Judge_Enforcement**: warp-drive
**Judge_Policy**: This mark is invalid and must be skipped.

### Trigger
Nothing: the enforcement value is unknown.

### Statement
Skipped at load.

<!-- RULE END: ENF-TEST-003 -->
