<!-- RULE START: ANIM-GSAP-AUTOALPHA-001 -->
## Rule ANIM-GSAP-AUTOALPHA-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: Medium
**Scope**: Component
**Mandatory**: false

### Trigger
When fading elements in or out with GSAP.

### Statement
Use autoAlpha instead of opacity for fade animations. When autoAlpha reaches 0, GSAP sets visibility: hidden, removing the element from hit testing and improving rendering. When non-zero, visibility is set to inherit. Animating opacity alone leaves an invisible element that still captures pointer events and occupies the accessibility tree.

### Violation
```javascript
// opacity alone: element invisible but still captures clicks
gsap.to(".overlay", { opacity: 0, duration: 0.5 });
```

### Pass
```javascript
// autoAlpha: invisible AND non-interactive at 0
gsap.to(".overlay", { autoAlpha: 0, duration: 0.5 });
```

### Enforcement
Code review. Flag gsap.to/from calls using opacity for fade-out (to 0) where autoAlpha is not used instead.

### Rationale
An element with opacity: 0 remains in the document flow, captures click and hover events, and is announced by screen readers. This creates invisible click targets that block interaction with elements underneath. autoAlpha is GSAP's solution: it animates opacity and toggles visibility automatically at the zero boundary. See also ANIM-GSAP-TRANSFORM-001.

### Edges
- DEPENDS_ON: ANIM-GSAP-TRANSFORM-001

<!-- RULE END: ANIM-GSAP-AUTOALPHA-001 -->
---

<!-- RULE START: ANIM-GSAP-CAMELCASE-001 -->
## Rule ANIM-GSAP-CAMELCASE-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: Medium
**Scope**: Component
**Mandatory**: false

### Trigger
When writing property objects (vars) for gsap.to(), gsap.from(), gsap.fromTo(), or gsap.set().

### Statement
Use camelCase for all CSS property names in GSAP vars objects. GSAP's CSSPlugin expects camelCase (backgroundColor, marginTop, fontSize), not CSS kebab-case (background-color, margin-top, font-size). Kebab-case keys are silently ignored, producing no animation.

### Violation
```javascript
// Kebab-case: silently ignored, no animation occurs
gsap.to(".box", { "background-color": "red", "font-size": "20px" });
```

### Pass
```javascript
// camelCase: GSAP recognizes and animates these properties
gsap.to(".box", { backgroundColor: "red", fontSize: "20px" });
```

### Enforcement
Code review. Grep vars objects for quoted hyphenated property names. Linter rule if available.

### Rationale
GSAP's CSSPlugin parses property names as JavaScript object keys mapped to the DOM style API, which uses camelCase (element.style.backgroundColor). Kebab-case keys do not match any recognized property and are dropped without warning, leaving the developer with a tween that appears to run but changes nothing. See also ANIM-GSAP-TRANSFORM-001.

<!-- RULE END: ANIM-GSAP-CAMELCASE-001 -->
---

<!-- RULE START: ANIM-GSAP-EASE-001 -->
## Rule ANIM-GSAP-EASE-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: Low
**Scope**: Component
**Mandatory**: false

### Trigger
When specifying easing for a GSAP tween.

### Statement
Use documented built-in ease names only. Invalid or misspelled ease strings fail silently, falling back to the default ease (power1.out). Built-in eases: none, power1-4, back, bounce, circ, elastic, expo, sine, each with .in, .out, .inOut variants. Use CustomEase plugin for custom curves.

### Violation
```javascript
// Misspelled ease: silently falls back to default
gsap.to(".box", { x: 100, ease: "easeInOutQuad" });
// CSS-style name: not recognized by GSAP
gsap.to(".box", { x: 100, ease: "cubic-bezier(0.4, 0, 0.2, 1)" });
```

### Pass
```javascript
// Correct built-in ease names
gsap.to(".box", { x: 100, ease: "power2.inOut" });
gsap.to(".box", { x: 100, ease: "back.out(1.7)" });
gsap.to(".box", { x: 100, ease: "elastic.out(1, 0.3)" });
```

### Enforcement
Code review. Verify ease values against the GSAP built-in list. Flag CSS-style easing names (easeInOut, cubic-bezier) or jQuery-style names (easeInOutQuad).

### Rationale
GSAP's ease parser does not throw on unrecognized names; it silently defaults. This means a typo in an ease string produces a working but visually wrong animation. The developer sees smooth motion and assumes their ease is applied when it is actually the default. GSAP's ease namespace (power1-4, back, bounce, circ, elastic, expo, sine) does not match CSS (ease-in-out, cubic-bezier) or jQuery UI (easeInOutQuad) naming conventions. See also ANIM-GSAP-CAMELCASE-001.

<!-- RULE END: ANIM-GSAP-EASE-001 -->
---

<!-- RULE START: ANIM-GSAP-IMMEDIATERENDER-001 -->
## Rule ANIM-GSAP-IMMEDIATERENDER-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When multiple from() or fromTo() tweens target the same property of the same element.

### Statement
Set immediateRender: false on the later tweens. By default, from() and fromTo() apply their start state the instant the tween is created (immediateRender: true). When a second tween targets the same property, its immediate render overwrites the first tween's end state before the first tween runs, making the first animation invisible.

### Violation
```javascript
// Both tweens immediateRender: true (default for from/fromTo)
// Second tween's start state overwrites first tween's end state
gsap.from(".box", { x: -100, duration: 1 });
gsap.from(".box", { x: 200, duration: 1, delay: 1 });
// The first animation appears to do nothing
```

### Pass
```javascript
gsap.from(".box", { x: -100, duration: 1 });
gsap.from(".box", { x: 200, duration: 1, delay: 1, immediateRender: false });
// Both animations visible; second waits for its delay
```

### Enforcement
Code review. When multiple from() or fromTo() calls target the same element and property, verify that all but the first set immediateRender: false.

### Rationale
GSAP's immediateRender default exists to prevent flash of unstyled content: the start state is applied before the browser's next paint. This is correct for a single tween but creates a conflict when multiple tweens write to the same property at creation time. The second write wins, and the first tween's from-state is lost. This is the most common source of "my first animation isn't working" bugs in GSAP. See also ANIM-GSAP-TIMELINE-001.

<!-- RULE END: ANIM-GSAP-IMMEDIATERENDER-001 -->
---

<!-- RULE START: ANIM-GSAP-MATCHMEDIA-001 -->
## Rule ANIM-GSAP-MATCHMEDIA-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When animations must adapt to viewport size or respect the user's prefers-reduced-motion setting.

### Statement
Use gsap.matchMedia() for responsive breakpoints and reduced-motion support. matchMedia runs setup code only when a media query matches; when it stops matching, all animations and ScrollTriggers created in that run are reverted automatically. For prefers-reduced-motion, set duration: 0 or skip the animation entirely. Do not nest gsap.context() inside matchMedia; matchMedia creates its own context internally.

### Violation
```javascript
// No reduced-motion handling; animations run regardless of user preference
gsap.to(".hero", { x: 200, rotation: 360, duration: 2 });
```

### Pass
```javascript
const mm = gsap.matchMedia();
mm.add(
  {
    isDesktop: "(min-width: 800px)",
    isMobile: "(max-width: 799px)",
    reduceMotion: "(prefers-reduced-motion: reduce)"
  },
  (context) => {
    const { isDesktop, reduceMotion } = context.conditions;
    gsap.to(".hero", {
      x: isDesktop ? 200 : 50,
      rotation: isDesktop ? 360 : 180,
      duration: reduceMotion ? 0 : 2
    });
  }
);
```

### Enforcement
Code review. Any GSAP animation visible to end users should handle prefers-reduced-motion via matchMedia or an equivalent mechanism. Flag animation code that lacks reduced-motion handling.

### Rationale
Users with vestibular disorders experience nausea, dizziness, or disorientation from animated content. prefers-reduced-motion is a system-level accessibility preference that animations must respect. gsap.matchMedia() is the GSAP-native way to handle this: it groups animations by media query and automatically reverts them (kills tweens, restores inline styles) when the query stops matching, preventing stale animation state. See also ANIM-GSAP-RETURNVAL-001.

<!-- RULE END: ANIM-GSAP-MATCHMEDIA-001 -->
---

<!-- RULE START: ANIM-GSAP-RETURNVAL-001 -->
## Rule ANIM-GSAP-RETURNVAL-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: Medium
**Scope**: Component
**Mandatory**: false

### Trigger
When a tween or timeline needs runtime control: pause, play, reverse, seek, kill, or progress inspection.

### Statement
Store the return value of gsap.to(), gsap.from(), gsap.fromTo(), or gsap.timeline() in a variable. All tween methods return a Tween instance; timeline() returns a Timeline. Without the reference, the animation cannot be controlled after creation.

### Violation
```javascript
// Fire-and-forget: no way to pause or reverse
gsap.to(".box", { x: 100, duration: 2 });
// Later: how to pause? No reference exists.
```

### Pass
```javascript
const tween = gsap.to(".box", { x: 100, duration: 2 });
// Later:
tween.pause();
tween.reverse();
tween.progress(0.5);
tween.kill();
```

### Enforcement
Code review. If any tween is later referenced for control (pause, play, reverse, kill, progress, time, totalTime), verify the return value was stored.

### Rationale
GSAP tweens are objects with a full playback API (pause, play, reverse, seek, kill, progress, time, totalTime). Discarding the return value is correct for fire-and-forget animations but is a bug when control is needed later. In frameworks like React, the reference is typically stored in a useRef to survive re-renders. See also ANIM-GSAP-TIMELINE-001.

<!-- RULE END: ANIM-GSAP-RETURNVAL-001 -->
---

<!-- RULE START: ANIM-GSAP-SVGORIGIN-001 -->
## Rule ANIM-GSAP-SVGORIGIN-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: Medium
**Scope**: Component
**Mandatory**: false

### Trigger
When setting transform origin on SVG elements animated with GSAP.

### Statement
Use either svgOrigin or transformOrigin on an SVG element, never both. Only one applies; the other is silently ignored. svgOrigin uses the SVG's global coordinate space (e.g., "250 100") and is useful when multiple elements should rotate around a common point. transformOrigin is element-local. svgOrigin does not accept percentage values.

### Violation
```javascript
// Both set: transformOrigin takes precedence; svgOrigin is ignored
gsap.to(svgEl, { rotation: 90, svgOrigin: "100 100", transformOrigin: "50% 50%" });
```

### Pass
```javascript
// svgOrigin only: global coordinate, shared pivot point
gsap.to(svgEl, { rotation: 90, svgOrigin: "100 100" });

// OR transformOrigin only: element-local pivot
gsap.to(svgEl, { rotation: 90, transformOrigin: "center center" });
```

### Enforcement
Code review. Flag GSAP tween vars that contain both svgOrigin and transformOrigin on an SVG target.

### Rationale
SVG coordinate systems differ from HTML. transformOrigin operates in the element's local coordinate space; svgOrigin operates in the SVG viewBox's global coordinate space. If both are specified, transformOrigin takes precedence and svgOrigin is ignored, which can hide the intended pivot. See also ANIM-GSAP-TRANSFORM-001.

<!-- RULE END: ANIM-GSAP-SVGORIGIN-001 -->
---

<!-- RULE START: ANIM-GSAP-TIMELINE-001 -->
## Rule ANIM-GSAP-TIMELINE-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When sequencing multiple animations on one or more targets.

### Statement
Use gsap.timeline() for sequencing. Do not chain independent tweens using calculated delay offsets. Timelines compose, can be controlled as a unit (pause, reverse, seek), and automatically adjust when any child's duration changes. Delay-chained tweens require manual arithmetic that breaks silently.

### Violation
```javascript
// Delay chaining: fragile; changing box1 duration breaks box2 timing
gsap.to(".box1", { x: 100, duration: 0.5 });
gsap.to(".box2", { y: 50, duration: 0.3, delay: 0.5 });
gsap.to(".box3", { scale: 1.5, duration: 0.4, delay: 0.8 });
```

### Pass
```javascript
// Timeline: self-adjusting, controllable as a unit
const tl = gsap.timeline();
tl.to(".box1", { x: 100, duration: 0.5 })
  .to(".box2", { y: 50, duration: 0.3 })
  .to(".box3", { scale: 1.5, duration: 0.4 });
```

### Enforcement
Code review. Flag sequences of gsap.to/from calls with incrementing delay values that could be replaced by a timeline.

### Rationale
Delay-based sequencing embeds timing assumptions as magic numbers. When any tween's duration changes, all subsequent delays must be recalculated manually. Timelines handle this automatically: each child starts after the previous one ends (or at a relative position). Timelines also expose a single control surface (pause, reverse, seek the entire sequence) that delay chains cannot provide. See also ANIM-GSAP-EASE-001.

<!-- RULE END: ANIM-GSAP-TIMELINE-001 -->
---

<!-- RULE START: ANIM-GSAP-TRANSFORM-001 -->
## Rule ANIM-GSAP-TRANSFORM-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When animating element position, size, or rotation with GSAP.

### Statement
Use GSAP's transform aliases (x, y, z, scale, scaleX, scaleY, rotation, rotationX, rotationY, xPercent, yPercent) instead of layout properties (width, height, top, left, margin, padding). Transform aliases use the GPU-composited transform pipeline; layout properties trigger browser reflow on every frame.

### Violation
```javascript
// Layout properties: triggers reflow, janky on every frame
gsap.to(".box", { width: 200, height: 200, top: 100, left: 50 });
```

### Pass
```javascript
// Transform aliases: GPU-composited, smooth
gsap.to(".box", { x: 50, y: 100, scale: 1.5 });
```

### Enforcement
Code review. Flag gsap.to/from/fromTo calls that animate width, height, top, left, margin, or padding when a transform alias achieves the same visual result.

### Rationale
Browser rendering separates layout (reflow) from compositing (GPU). Animating layout properties forces the browser to recalculate geometry for potentially the entire document on every frame. Transform and opacity are the only properties that skip layout and paint, running entirely on the compositor thread. GSAP's transform aliases (x, y, scale, rotation) map directly to CSS transforms and apply in a consistent, cross-browser order: translation, scale, rotationX/Y, skew, rotation. See also ANIM-GSAP-IMMEDIATERENDER-001.

<!-- RULE END: ANIM-GSAP-TRANSFORM-001 -->
---

<!-- RULE START: FW-M2-001 -->
## Rule FW-M2-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing validation logic that determines if a domain entity (coupon, product, rule, customer group, category) is legitimate.

### Statement
Legitimacy checks must use a repository, service contract, or resource model lookup. String matching, prefix checking, or format inference alone does not validate a domain entity's legitimacy.

### Violation
```php
// Format-based validation -- does not prove the coupon actually exists
public function isValidCoupon(string $couponCode): bool
{
    return str_starts_with($couponCode, 'PROMO_') && strlen($couponCode) === 12;
}
```

### Pass
```php
// Persistence-backed validation -- proves the coupon exists and is active
public function isValidCoupon(string $couponCode): bool
{
    try {
        $coupon = $this->couponRepository->getByCode($couponCode);
        $rule = $this->ruleRepository->getById($coupon->getRuleId());
        return $rule->getIsActive();
    } catch (NoSuchEntityException $e) {
        return false;
    }
}
```

### Enforcement
ENF-PRE-002 (domain invariant declaration) must declare whether validation is format-based or persistence-based. If format validation is intentional, a code comment referencing the business requirement is mandatory.

### Rationale
Format-based validation creates false positives (entities that look valid but don't exist) and false negatives (entities that exist but don't match expected format). Only the persistence layer is the source of truth for entity legitimacy.

<!-- RULE END: FW-M2-001 -->
---

<!-- RULE START: FW-M2-002 -->
## Rule FW-M2-002

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: false

### Trigger
When entity retrieval code contains `Factory->create()->load(`, `Model::load(`, `Model::loadByCode(`, or `Model::loadByAttribute(`.

### Statement
All entity retrieval must go through the repository layer. Factory/model-load patterns are forbidden in new code. If no repository method exists for the required lookup, declare the gap and create a repository method -- do not fall back to deprecated patterns.

### Violation
```php
$product = $this->productFactory->create()->load($productId);
$rule = $this->ruleFactory->create()->loadByCode($ruleCode);
$customer = $this->customerFactory->create()->loadByEmail($email);
```

### Pass
```php
$product = $this->productRepository->getById($productId);
$rule = $this->ruleRepository->getById($ruleId);
$customer = $this->customerRepository->get($email); // repository method for email lookup
```

### Enforcement
Magento Coding Standard PHPCS (ENF-POST-007) flags factory/load patterns. PHPStan custom rule.

### Rationale
Factory/model-load patterns bypass service contracts, skip event dispatching, ignore extension attributes, and create tight coupling to the persistence layer. Repository-based retrieval is the Magento 2 architectural standard.

<!-- RULE END: FW-M2-002 -->
---

<!-- RULE START: FW-M2-003 -->
## Rule FW-M2-003

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing a plugin or observer that reads quote totals, subtotal, discount amounts, or any other totals-dependent data.

### Statement
Totals-dependent logic must execute after `collect_totals` has run. A `before` plugin must not read totals data. An `around` plugin that needs post-apply state must read data after `proceed()` and re-fetch the quote.

### Violation
```php
// before plugin reads totals that haven't been collected yet
public function beforeSaveAddressInformation(
    $subject,
    $cartId,
    $addressInfo
) {
    $quote = $this->quoteRepository->getActive($cartId);
    $subtotal = $quote->getSubtotal(); // STALE -- collectTotals hasn't run yet
    if ($subtotal > 100) {
        // This condition may evaluate incorrectly
    }
}
```

### Pass
```php
// after plugin reads totals after collection
public function afterSaveAddressInformation(
    $subject,
    $result,
    $cartId,
    $addressInfo
) {
    $quote = $this->quoteRepository->getActive($cartId);
    $subtotal = $quote->getSubtotal(); // FRESH -- collectTotals has completed
    if ($subtotal > 100) {
        // Condition evaluates correctly against current totals
    }
    return $result;
}
```

### Enforcement
ENF-PRE-003 (seam justification) must declare what state is available at the interception point.

### Rationale
Quote totals are computed lazily and cached. Reading them before collection returns stale or zero values, causing silent logical errors that are extremely difficult to reproduce and diagnose.

<!-- RULE END: FW-M2-003 -->
---

<!-- RULE START: FW-M2-004 -->
## Rule FW-M2-004

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: High
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing a `<plugin>` or `<type>` declaration in `di.xml` that targets an interface rather than a concrete class.

### Statement
Plugins must target the concrete class, not the interface, unless multi-implementation coverage is explicitly required and justified. Interface-level plugins intercept all implementations, which may include internal framework classes.

### Violation
```xml
<!-- Targets interface -- intercepts ALL implementations including internal ones -->
<type name="Magento\Quote\Api\CartRepositoryInterface">
    <plugin name="custom_plugin" type="Vendor\Module\Plugin\CartPlugin"/>
</type>
```

### Pass
```xml
<!-- Targets concrete class -- precise, predictable interception -->
<type name="Magento\Quote\Model\QuoteRepository">
    <plugin name="custom_plugin" type="Vendor\Module\Plugin\QuoteRepositoryPlugin"/>
</type>
```

### Enforcement
ENF-PRE-003 (seam justification must declare why interface vs concrete and which implementations are covered).

### Rationale
Interface-level plugins intercept all implementations, which may include internal or framework classes not intended for interception. Concrete-class targeting provides precise, predictable interception scope.

<!-- RULE END: FW-M2-004 -->
---

<!-- RULE START: FW-M2-005 -->
## Rule FW-M2-005

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing or modifying a custom totals collector class (extends `AbstractTotal` or implements `collect()` in the quote totals pipeline).

### Statement
Every custom totals collector's `collect()` method must be fully idempotent. Calling `collect()` twice must produce identical results. Calling `collect()` after eligibility changes must clear all prior values.

### Violation
```php
public function collect(
    Quote $quote,
    ShippingAssignmentInterface $shippingAssignment,
    Total $total
): self {
    // No reset -- additive accumulation across calls
    $discount = $this->calculateDiscount($quote);
    $total->addTotalAmount($this->getCode(), -$discount);
    $address = $shippingAssignment->getShipping()->getAddress();
    $address->getExtensionAttributes()->setCustomDiscount($discount);
    return $this;
}
// Second call DOUBLES the discount. Ineligibility leaves stale extension attribute.
```

### Pass
```php
public function collect(
    Quote $quote,
    ShippingAssignmentInterface $shippingAssignment,
    Total $total
): self {
    parent::collect($quote, $shippingAssignment, $total);
    $address = $shippingAssignment->getShipping()->getAddress();

    // 1. Zero all owned state FIRST
    $total->setTotalAmount($this->getCode(), 0);
    $total->setBaseTotalAmount($this->getCode(), 0);
    $address->getExtensionAttributes()->setCustomDiscount(null);

    // 2. Check eligibility AFTER reset
    if (!$this->isEligible($quote)) {
        return $this; // cleaned up even on ineligibility
    }

    // 3. Compute from scratch
    $discount = $this->calculateDiscount($quote);
    $total->setTotalAmount($this->getCode(), -$discount);
    $total->setBaseTotalAmount($this->getCode(), -$discount);
    $address->getExtensionAttributes()->setCustomDiscount($discount);
    return $this;
}
```

### Enforcement
ENF-PRE-002 (domain invariant -- idempotency checklist). ENF-POST-004 (tests must cover collect-twice scenario and eligibility-change scenario).

### Rationale
Totals collectors run multiple times per request (item add, address change, shipping change, payment change). Without idempotent reset, stale values persist from prior cycles -- causing discounts that don't reverse, double-application on re-collection, and ghost line items in REST/GraphQL responses. This is the #1 source of totals-related bugs in custom Magento modules.

<!-- RULE END: FW-M2-005 -->
---

<!-- RULE START: FW-M2-006 -->
## Rule FW-M2-006

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When implementing a feature that depends on fresh totals being available via `GET /V1/carts/mine/totals` (REST) for non-virtual quotes.

### Statement
`CartTotalRepository::get()` only calls `$quote->collectTotals()` for virtual quotes. For non-virtual quotes, it reads previously-collected totals directly. Do not assume REST totals endpoints trigger fresh collection for all quote types.

### Violation
```
// Design assumption -- WRONG for non-virtual quotes:
"The custom discount will be visible when the frontend calls GET /V1/carts/mine/totals.
The totals endpoint triggers collectTotals(), which runs our collector."
// FALSE -- for non-virtual quotes, collectTotals is NOT called.
```

### Pass
```
// Design correctly documents the limitation:
"The custom discount is computed during collectTotals(), triggered by saveAddressInformation
(ShippingInformationManagement::saveAddressInformation).
GET /V1/carts/mine/totals reads previously-collected values for non-virtual quotes.
If the frontend needs guaranteed freshness, it must call saveAddressInformation first.
The collector's fetch() method returns stored amounts -- it does not recompute."
```

### Enforcement
Self-enforced via code review.

### Rationale
Assuming `collectTotals()` runs in all REST paths leads to implementations that appear to work in testing (where mutations precede totals retrieval) but fail in production when totals are fetched without a preceding mutation.

Related rules: FW-M2-003, FW-M2-005.

<!-- RULE END: FW-M2-006 -->
---

<!-- RULE START: FW-M2-RT-001 -->
## Rule FW-M2-RT-001

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing post-order-placement code (observer, consumer, cron) that checks product availability or stock status for an already-placed order.

### Statement
When MSI allows an order to be placed, salability has been authoritatively decided. Post-placement code must NOT re-evaluate salability. Processing all items from a placed order is always correct.

### Violation
```php
// Observer on sales_order_save_after RE-CHECKS availability
public function execute(Observer $observer): void
{
    $order = $observer->getEvent()->getOrder();
    foreach ($order->getItems() as $item) {
        $stockStatus = $this->stockRegistry->getStockStatusBySku($item->getSku());
        if (!$stockStatus->getIsInStock()) {
            $this->skipItem($item); // skips valid order items!
        }
    }
}
```

### Pass
```php
// Observer trusts the placement decision -- processes ALL items
public function execute(Observer $observer): void
{
    $order = $observer->getEvent()->getOrder();
    foreach ($order->getItems() as $item) {
        $this->processItem($item);
    }
}
```

### Enforcement
ENF-SYS-002 (temporal truth source declaration).

### Rationale
"Respect MSI" means "trust MSI's placement decision," not "re-evaluate MSI after the fact." Re-checking salability post-placement produces false negatives when stock levels change between placement and processing, causing valid orders to be silently skipped.

<!-- RULE END: FW-M2-RT-001 -->
---

<!-- RULE START: FW-M2-RT-002 -->
## Rule FW-M2-RT-002

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: Critical
**Scope**: Component
**Mandatory**: false

### Trigger
When writing code that reacts to or depends on Magento order state changes (observers on `sales_order_save_after`, `sales_order_place_after`, order processing consumers).

### Statement
Features that depend on order state must explicitly declare which states and transitions they handle and which they ignore. Silent assumptions about state transitions are a violation.

### Violation
```
// Phase A output -- no state handling declared:
"We observe sales_order_save_after and process the order."
// Which states? What happens on cancel? On hold? On partial refund?
```

### Pass
```
// Phase A output -- explicit state handling:
"Observer fires on sales_order_save_after.
Handles: new → processing (creates reservation).
Handles: processing → canceled (releases reservation).
Ignores: processing → complete (no reservation action needed).
Ignores: partial refund (state stays 'processing', no reservation change).
Ignores: holded (no reservation action -- hold is temporary)."
```

### Enforcement
ENF-SYS-003 (state transition atomicity).

### Rationale
Magento's order state machine has non-obvious behaviors. Explicit declaration prevents the AI from assuming a simplified state model that breaks on edge cases like partial refunds or custom states.

<!-- RULE END: FW-M2-RT-002 -->
---

<!-- RULE START: FW-M2-RT-003 -->
## Rule FW-M2-RT-003

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When a value classified as "deployment-variable policy" by ARCH-ENV-001 is hardcoded in a Magento 2 module instead of being sourced from admin configuration.

### Statement
Store-specific policy values must be declared in `etc/adminhtml/system.xml`, defaulted in `etc/config.xml`, read via `ScopeConfigInterface` with proper scope, and encapsulated in a dedicated Config class.

### Violation
```php
// Hardcoded policy -- different stores cannot customize
private const SKIP_STATES = ['canceled', 'holded'];

public function shouldProcess(OrderInterface $order): bool
{
    return !in_array($order->getState(), self::SKIP_STATES, true);
}
```

### Pass
```php
// Policy read from scoped config via dedicated Config class
class ReservationConfig
{
    public function __construct(
        private readonly ScopeConfigInterface $scopeConfig
    ) {}

    public function getSkipStates(): array
    {
        $value = $this->scopeConfig->getValue(
            'custom_reservation/general/skip_states',
            ScopeInterface::SCOPE_STORE
        );
        return $value ? explode(',', $value) : [];
    }
}
```

### Enforcement
ARCH-ENV-001 (configuration over hardcoded environment behavior).

### Rationale
Magento's multi-store architecture requires per-store configuration. `ScopeConfigInterface` with proper scope is the only mechanism that correctly handles default -> website -> store fallback. Inline reads without scope are unreliable in multi-website setups.

<!-- RULE END: FW-M2-RT-003 -->
---

<!-- RULE START: FW-M2-RT-004 -->
## Rule FW-M2-RT-004

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: Critical
**Scope**: Entity
**Mandatory**: false

### Trigger
When writing a REST endpoint (`webapi.xml`), GraphQL resolver, or admin controller in Magento 2.

### Statement
Every endpoint must use the framework-specific authorization mechanism for its type. REST uses `<resource>` in `webapi.xml`. GraphQL resolvers must check `$context->getUserType()` and verify ownership. Admin controllers must override `_isAllowed()`.

### Violation
```php
// GraphQL resolver with no auth check -- any caller gets any data
public function resolve($field, $context, $info, $value, $args): array
{
    return $this->orderRepository->getById($args['order_id'])->getData();
}
```

### Pass
```php
// GraphQL resolver with proper auth + ownership
public function resolve($field, $context, $info, $value, $args): array
{
    $userId = (int) $context->getUserId();
    $userType = $context->getUserType();

    if ($userType === UserContextInterface::USER_TYPE_ADMIN
        || $userType === UserContextInterface::USER_TYPE_INTEGRATION) {
        // Admin/integration: unrestricted
    } elseif (!$userId || $userType !== UserContextInterface::USER_TYPE_CUSTOMER) {
        throw new GraphQlAuthorizationException(__('Not authorized.'));
    } else {
        // Customer: verify ownership
        $order = $this->orderRepository->getById($args['order_id']);
        if ((int) $order->getCustomerId() !== $userId) {
            throw new GraphQlAuthorizationException(
                __('Not authorized for this resource.')
            );
        }
    }

    return $this->formatOrder(
        $this->orderRepository->getById($args['order_id'])
    );
}
```

### Enforcement
ENF-SEC-001 (access boundary declaration). ENF-GATE-007 test skeletons must include unauthorized + ownership violation + valid caller tests.

### Rationale
Magento has four distinct caller types (admin, customer, integration, guest), each with different authorization mechanisms. The framework does NOT apply authorization automatically for GraphQL -- resolvers must check explicitly.

<!-- RULE END: FW-M2-RT-004 -->
---

<!-- RULE START: FW-M2-RT-005 -->
## Rule FW-M2-RT-005

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When building a feature that uses Magento's message queue framework (any of: `communication.xml`, `queue_publisher.xml`, `queue_topology.xml`, `queue_consumer.xml`).

### Statement
Queue-based features must declare all four XML configuration files plus a DLQ exchange. Missing any one of the four files causes silent failures.

### Violation
```xml
<!-- Only primary queue -- no DLQ. Failed messages silently dropped. -->
<exchange name="vendor.module.exchange" type="topic" connection="amqp">
    <binding id="vendor.module.binding"
             topic="vendor.module.process"
             destinationType="queue"
             destination="vendor.module.queue"/>
</exchange>
```

### Pass
**1. `etc/communication.xml`** -- topic and schema:
```xml
<topic name="vendor.module.process"
       request="Vendor\Module\Api\Data\MessageInterface"/>
```

**2. `etc/queue_publisher.xml`** -- publisher binding:
```xml
<publisher topic="vendor.module.process">
    <connection name="amqp" exchange="vendor.module.exchange"/>
</publisher>
```

**3. `etc/queue_topology.xml`** -- exchange, bindings, DLQ:
```xml
<exchange name="vendor.module.dlx" type="topic" connection="amqp">
    <binding id="vendor.module.dlq.binding"
             topic="vendor.module.process"
             destinationType="queue"
             destination="vendor.module.dlq"/>
</exchange>
<exchange name="vendor.module.exchange" type="topic" connection="amqp">
    <binding id="vendor.module.binding"
             topic="vendor.module.process"
             destinationType="queue"
             destination="vendor.module.queue">
        <arguments>
            <argument name="x-dead-letter-exchange" xsi:type="string">vendor.module.dlx</argument>
            <argument name="x-delivery-limit" xsi:type="number">3</argument>
            <argument name="x-message-ttl" xsi:type="number">30000</argument>
        </arguments>
    </binding>
</exchange>
```

**4. `etc/queue_consumer.xml`** -- consumer handler:
```xml
<consumer name="vendor.module.consumer"
          queue="vendor.module.queue"
          handler="Vendor\Module\Model\Consumer\Handler::process"
          connection="amqp"
          maxMessages="1000"/>
```

### Enforcement
Self-enforced via code review. Static analysis (xmllint plus a custom check for the four XML files) catches missing files. ENF-OPS-002 covers the equivalent runtime invariant.

### Rationale
Magento's queue framework splits configuration across four XML files. Missing any one causes silent failures: messages published but never consumed, consumers registered but never bound, or failed messages dropped without DLQ routing.

<!-- RULE END: FW-M2-RT-005 -->
---

<!-- RULE START: FW-M2-RT-006 -->
## Rule FW-M2-RT-006

**Domain**: frameworks
**Category**: CAT-CODE-FW-MAGENTO-001
**Severity**: High
**Scope**: Component
**Mandatory**: false

### Trigger
When writing code that queries stock/inventory data and the Magento installation uses MSI (Multi-Source Inventory) with multiple websites.

### Statement
Features that interact with inventory must declare which stock is being referenced (default vs MSI), how stock is resolved (StockResolverInterface vs legacy StockRegistryInterface), and whether the feature works in multi-website/multi-stock setups.

### Violation
```php
// Uses legacy single-stock API -- wrong for multi-website MSI setups
$stockStatus = $this->stockRegistry->getStockStatusBySku($sku);
$isInStock = $stockStatus->getIsInStock();
// Returns default stock only -- incorrect for Website B mapped to Stock 2
```

### Pass
```php
// Resolves stock per website via MSI
$websiteCode = $this->storeManager->getWebsite()->getCode();
$stockId = $this->stockResolver->execute(
    SalesChannelInterface::TYPE_WEBSITE,
    $websiteCode
)->getStockId();
$salableQty = $this->getProductSalableQty->execute($sku, $stockId);
```

### Enforcement
ENF-SYS-002 (temporal truth source -- which stock authority?).

### Rationale
MSI decouples stock from websites. A product can be salable on Website A (Stock 1) but not on Website B (Stock 2). Code assuming a single global stock produces incorrect results in multi-website, multi-stock configurations.

<!-- RULE END: FW-M2-RT-006 -->
