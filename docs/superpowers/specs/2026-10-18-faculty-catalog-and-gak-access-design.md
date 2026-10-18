# Faculty Catalog and GAK Access Design

## Goal

Add the faculty/course structure shown in the provided exam-overlap PDF while allowing each faculty's copy of a repeated subject to grow independently. Introduce one 500 KGS access product for the entire GAK group.

## Confirmed Requirements

- Keep the existing Lech (Лечебное дело) catalog and its subject keys stable wherever possible.
- Add faculty catalog entries for Pediatrics (Педиатрия), Dentistry (Стоматология), Medical-Preventive Care (МПД), and Pharmacy (Фармация). Extend, rather than replace, the existing Pediatrics catalog.
- Add repeated subjects at the faculty/course placements listed in `Экзамены_совпадения_лечебное_дело.pdf`. Omit rows marked `нет` and rows explicitly excluded by the PDF.
- Repeated subjects must have faculty-specific identity, question history, access, and future question additions. Existing questions seed the new faculty-specific bank; future faculty-specific questions are added only to that bank.
- Current purchases do not record faculty. Existing access must not be lost when a currently shared subject is split. Preserve each legacy entitlement on both resulting faculty versions where its original faculty cannot be determined.
- Choosing the GAK product and paying 500 KGS grants access to every subject/section inside the GAK group in its catalog context, not a separate 500 KGS charge per subsection.
- Bot and web application must show the same catalog, price, and access decisions because they share the production database and question model.

## PDF Placements

The source faculty is Lech. The other faculty placements to add are:

- Pediatrics: Normal Anatomy (1), Normal Physiology (2), Histology (2), Biochemistry (2), Microbiology/Virology/Immunology (2), Basic Pharmacology (3), Propaedeutics of Internal Medicine (3), Propaedeutics of Childhood Diseases (3), Pathological Physiology (3), ENT (4), Ophthalmology (4), Dermatovenereology (4), Obstetrics and Gynecology (5), VMP-EM (4), Infectious Diseases (5).
- Dentistry: Normal Anatomy (1), Normal Physiology (1), Histology (2), Microbiology/Virology/Immunology (2), VMP-EM (4).
- Medical-Preventive Care (МПД): Normal Anatomy (1), Normal Physiology (2), Histology (2), Propaedeutics of Internal Medicine (3), Pathological Physiology (3), General Hygiene (3), Dermatovenereology (4), Obstetrics and Gynecology (4), VMP-EM (4), Infectious Diseases (5).
- Pharmacy: Normal Anatomy (1), Normal Physiology (1), Biochemistry (3), VMP-EM (4).

The existing Pediatrics mapping must be reconciled with these placements, including its current shared subject keys. The Lech source placements are the reference banks for these copies. Before importing, verify the Lech Normal Physiology key and bank: the current local faculty map does not list it in course 2, although its questions were previously added. Do not create an empty or duplicate source subject if the production data uses a different key. The PDF has no matching rows for GAK; the GAK group remains a distinct catalog product and is not copied based on this table.

## Proposed Data and Access Model

### Faculty-specific subject identity

Represent each repeated faculty/course subject with a unique subject key, rather than reusing one global key across faculties. Keep current Lech keys unchanged to avoid rewriting the source catalog. Give each other faculty/course placement its own stable key. Seed its questions from the existing source subject bank, deduplicating within the destination key; do not modify the source bank. New imports must target the faculty-specific key explicitly.

Because the legacy `purchases`, trials, question history, exam log, and question-cycle records are keyed by subject but not faculty, migrations must be idempotent and must preserve historical rows. For existing purchases attached to a shared legacy key, grant equivalent access to both the Lech and new faculty-specific keys where the old purchase cannot be attributed. Preserve expiration timestamps; do not delete or shorten the original purchase. Copy legacy trial counts and question/exam/cycle history to the new faculty-specific key as well, so a split does not reset usage or make already-seen shared questions appear unseen. Keep original rows for audit/history compatibility.

### GAK bundle

Model GAK as a single access entitlement (stable group key) that is checked for every child subject in the GAK group. Keep any existing child-subject entitlements valid. Make the 500 KGS price explicit and consistent across Bot and Web purchase initiation/confirmation. The GAK purchase must grant the bundle key once and make all nested sections available; it must not create multiple separately priced purchases.

### Catalog compatibility

Keep existing callback and API behavior for non-GAK subjects. Catalog discovery, tests, progress, statistics, and question selection must use the selected faculty-specific subject key so users see only that faculty's bank and history. Shared account identity across Telegram and Web continues using the same account mapping as today.

## Migration and Rollout

1. Take a Fly volume snapshot and record counts for questions, purchases, trials, histories, and exam logs for all subject keys affected.
2. Resolve and record the canonical Lech subject key and question count for every source bank, especially Normal Physiology.
3. Add faculty-specific bank keys and GAK bundle behavior in a backward-compatible migration. Copy questions and preserve entitlements transactionally; make repeat startup/deploy safe.
4. Verify source bank counts remain unchanged, destination banks have expected counts, and every existing affected purchase still grants its prior access.
5. Test Bot and Web catalog, question selection, progress/history isolation, free-trial behavior, purchase price display, and GAK bundle access.
6. Deploy only after tests and a read-only production migration preview pass. Verify Fly health and database counts after deploy.

## Acceptance Criteria

- Each PDF-listed faculty/course placement appears once in the correct catalog, with omitted placements absent.
- Repeated subjects use different question/history/access keys across faculties; adding a question to one bank does not surface it in another.
- Existing Lech catalog, questions, purchase records, access, and progress remain intact.
- Every user entitled through a legacy shared subject key retains access after the split; no existing paid access is removed or shortened. Existing trial counts and history are not reset by the split.
- One GAK purchase for 500 KGS unlocks every nested GAK subject; no per-section charge is required. Existing child-key access continues working.
- Bot and Web agree on catalog, price, and access.
- The migration can run more than once without duplicating questions or entitlements.

## Open Detail

Confirm the precise catalog parent of the GAK bundle when implementing: current confirmed hierarchy is `Лечебное дело → 6 курс → ГАК → разделы`. This design treats that GAK group as the 500 KGS product; it does not presume GAK catalogs for other faculties.
