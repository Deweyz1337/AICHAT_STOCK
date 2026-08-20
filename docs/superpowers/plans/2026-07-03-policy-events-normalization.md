# Policy Events Normalization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Normalize `backend/policies/fixtures/policies.json` so promoted legal events become full policies, timeline-only events are imported and exposed by API, and current 46-policy import behavior remains backward-compatible.

**Architecture:** Keep `Policy` as the canonical object for full policy writeups. Add `PolicyEvent` for milestones, implementation dates, amendments, and timeline items that should not become full policies. Treat `backend/policies/fixtures/policies.json` as the backend import source; update the frontend export script or retire it before fixture edits so it cannot silently drop `events`.

**Tech Stack:** Django REST Framework, Django migrations, JSON fixture importer, React + TypeScript + TanStack Query, Tailwind-style utility classes.

---

## Source Files And Responsibilities

- `backend/policies/fixtures/policies.json`: normalized production fixture containing `categories`, `policies`, and `events`.
- `scratch/policies_events_audit_20260703.md`: audit source for event decisions; read-only reference.
- `backend/policies/models.py`: add `PolicyEvent` model.
- `backend/policies/migrations/0002_policyevent.py`: create `policy_events` table and M2M relation to policies.
- `backend/policies/admin.py`: register `PolicyEvent`.
- `backend/policies/serializers.py`: add event serializer matching frontend shape.
- `backend/policies/views.py`: add event list/detail endpoints with optional list filters.
- `backend/policies/urls.py`: expose `/api/v1/policies/events/` and `/api/v1/policies/events/<id>/`; event routes must appear before `<str:pk>/`.
- `backend/policies/management/commands/import_policies.py`: keep current category/policy import, then optionally import events.
- `frontend/src/lib/policyTimeline/types.ts`: add `PolicyEvent` and mixed timeline types.
- `frontend/src/lib/api/policies.ts`: add `fetchPolicyEvents`.
- `frontend/src/lib/hooks/usePolicies.ts`: add `usePolicyEvents`.
- `frontend/src/components/policy/PolicyTimeline.tsx`: either extend to render policies plus events or create a focused event timeline component.
- `frontend/src/pages/PolicyPage.tsx`: fetch events and display timeline milestones without duplicating promoted policies.
- `frontend/scripts/export-policies.mjs`: update or deprecate so it preserves `events`.

---

## Phase 0: Freeze Current State

### Task 0.1: Confirm fixture counts before edits

**Files:** none.

- [ ] **Step 1: Run fixture count check**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
@'
import json
from pathlib import Path
data = json.loads(Path("backend/policies/fixtures/policies.json").read_text(encoding="utf-8"))
print(len(data.get("categories", [])), len(data.get("policies", [])), len(data.get("events", [])))
'@ | python -
```

Expected:

```text
7 46 70
```

- [ ] **Step 2: Record current checksum**

Run:

```powershell
Get-FileHash -Algorithm SHA256 backend\policies\fixtures\policies.json
```

Expected: command succeeds; paste hash into the implementation notes before changing the fixture.

---

## Phase 1: Normalize Fixture Data

### Task 1.1: Decide final promoted policy IDs

**Files:**
- Modify: `backend/policies/fixtures/policies.json`
- Reference: `scratch/policies_events_audit_20260703.md`

- [ ] **Step 1: Reserve IDs after `p46`**

Use this mapping. Source QA verified `p56/e17` from the official Party document portal, so keep contiguous IDs:

```text
p47: Nghị định 161/2026/NĐ-CP - lương cơ sở 2026
p48: Luật Chuyển đổi số 2025
p49: Luật Thương mại điện tử 2025
p50: Luật Xây dựng 2025
p51: Luật Hàng không dân dụng Việt Nam 2025
p52: Luật An ninh mạng 2025
p53: Luật Công nghệ cao 2025
p54: Luật Dân số 2025
p55: Gia hạn nộp thuế và tiền thuê đất năm 2026
p56: Nghị quyết về phát triển kinh tế có vốn đầu tư nước ngoài
p57: Luật Trí tuệ nhân tạo 2025
p58: Luật Việc làm 2025
p59: Nghị định 293/2025/NĐ-CP - lương tối thiểu vùng 2026
p60: Luật Đường sắt 2025
p61: Luật Năng lượng nguyên tử 2025
p62: Luật Bảo hiểm tiền gửi 2025
p63: Gia hạn nộp thuế và tiền thuê đất năm 2025
p64: Điều chỉnh Quy hoạch điện VIII
p65: Cơ chế điều chỉnh giá bán lẻ điện bình quân
p66: Luật Điện lực 2024
```

- [ ] **Step 2: Use official source for p56**

For `p56`, replace the weak fixture source with the official document URL:

```text
https://tulieuvankien.dangcongsan.vn/van-ban-cua-dang/nghi-quyet-so-10-nq-tw-ngay-08-6-2026-cua-bo-chinh-tri-ve-phat-trien-kinh-te-co-von-dau-tu-nuoc-ngoai.html
```

### Task 1.2: Promote events into full policy records

**Files:**
- Modify: `backend/policies/fixtures/policies.json`

- [ ] **Step 1: For each promoted policy, create a full policy object**

Each new policy object must include all fields currently required by `import_policies.py`:

```json
{
  "id": "p47",
  "legal_ref": "Nghị định 161/2026/NĐ-CP",
  "category_code": "labor_insurance",
  "effective_date": "2026-07-01",
  "end_date": null,
  "source_url": "PRIMARY_SOURCE_URL",
  "extra_sources": [],
  "impact_sectors": [],
  "title": { "vi": "", "en": "", "cn": "", "tw": "" },
  "one_liner": { "vi": "", "en": "", "cn": "", "tw": "" },
  "context": { "vi": "", "en": "", "cn": "", "tw": "" },
  "key_provisions": { "vi": "", "en": "", "cn": "", "tw": "" },
  "impact": { "vi": "", "en": "", "cn": "", "tw": "" },
  "conclusion": { "vi": "", "en": "", "cn": "", "tw": "" },
  "affected_groups": { "vi": [], "en": [], "cn": [], "tw": [] },
  "opportunity_sectors": { "vi": [], "en": [], "cn": [], "tw": [] }
}
```

Replace empty strings/arrays with real content before import. Do not add partial policies with empty user-facing content.

- [ ] **Step 2: Split bundled events**

For `e11`, create two separate policies:

```text
e11 -> p52 Luật An ninh mạng 2025
e11 -> p53 Luật Công nghệ cao 2025
```

For `e31`, create two separate policies:

```text
e31 -> p60 Luật Đường sắt 2025
e31 -> p61 Luật Năng lượng nguyên tử 2025
```

- [ ] **Step 3: Keep effective-date event only when it adds timeline value**

Keep `e28` and point it to `p58`; keep `e29` and point it to `p59`. Remove or mark low-priority duplicated passage events once their full policies exist.

### Task 1.3: Fix timeline-only event metadata

**Files:**
- Modify: `backend/policies/fixtures/policies.json`

- [ ] **Step 1: Correct known category/relationship issues**

Make these corrections:

```text
e48.category_code: land_realestate -> tax_fiscal
e61.related_policies: ["p36"] -> []
e28.related_policies: ["p32"] -> ["p58"] after p58 exists
e29.related_policies: ["p10"] -> ["p59"] after p59 exists
```

- [ ] **Step 2: Merge policy-updating events into target policies**

Refresh target policy content and sources for:

```text
e16 -> p21
e18 -> p29
e20 -> p44
e24 -> p25
e32 -> p44
e37 -> p1
e45 -> p28
e58 -> p25
e65 -> p21
e66 -> p14
```

For `p21`, update `legal_ref`, `source_url`, `extra_sources`, and body text so the policy reflects Nghị định 57/2025 replacing Nghị định 80/2024 and Nghị định 243/2026 amending the DPPA framework.

### Task 1.4: Validate normalized JSON

**Files:** none.

- [ ] **Step 1: Parse JSON and validate IDs**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
@'
import json
from collections import Counter
from pathlib import Path
data = json.loads(Path("backend/policies/fixtures/policies.json").read_text(encoding="utf-8"))
for key in ("categories", "policies", "events"):
    print(key, len(data.get(key, [])))
policy_ids = [p["id"] for p in data["policies"]]
event_ids = [e["id"] for e in data.get("events", [])]
print("duplicate policy ids", [k for k,v in Counter(policy_ids).items() if v > 1])
print("duplicate event ids", [k for k,v in Counter(event_ids).items() if v > 1])
missing = []
for e in data.get("events", []):
    for pid in e.get("related_policies", []):
        if pid not in policy_ids:
            missing.append((e["id"], pid))
print("missing related policies", missing)
'@ | python -
```

Expected:

```text
duplicate policy ids []
duplicate event ids []
missing related policies []
```

---

## Phase 2: Backend PolicyEvent Support

### Task 2.1: Add PolicyEvent model

**Files:**
- Modify: `backend/policies/models.py`
- Create: `backend/policies/migrations/0002_policyevent.py`

- [ ] **Step 1: Add model**

Add this model after `Policy`:

```python
class PolicyEvent(models.Model):
    """
    A timeline milestone related to one or more policies.
    ID uses string primary key (e1, e2, ...) to stay aligned with fixture data.
    """
    id = models.CharField(max_length=32, primary_key=True)
    category = models.ForeignKey(
        PolicyCategory,
        on_delete=models.PROTECT,
        related_name='events',
        db_column='category_code',
    )
    date = models.DateField()
    title = models.JSONField()
    description = models.JSONField()
    source_url = models.URLField(max_length=500)
    related_policies = models.ManyToManyField(
        Policy,
        related_name='events',
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'policy_events'
        ordering = ['-date']
        indexes = [
            models.Index(fields=['category', '-date']),
            models.Index(fields=['date']),
        ]

    def __str__(self):
        title = self.title
        ref = title.get('vi', self.id) if isinstance(title, dict) else self.id
        return f'{self.id} - {ref}'
```

- [ ] **Step 2: Make migrations**

Run:

```powershell
cd backend
python manage.py makemigrations policies
```

Expected: creates `backend/policies/migrations/0002_policyevent.py`.

### Task 2.2: Add serializer and admin

**Files:**
- Modify: `backend/policies/serializers.py`
- Modify: `backend/policies/admin.py`

- [ ] **Step 1: Serializer**

Add import:

```python
from .models import PolicyCategory, Policy, PolicyEvent
```

Add serializer:

```python
class PolicyEventSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source='category_id')
    related_policies = serializers.PrimaryKeyRelatedField(many=True, read_only=True)

    class Meta:
        model = PolicyEvent
        fields = [
            'id', 'category', 'date', 'title', 'description',
            'source_url', 'related_policies',
        ]
```

- [ ] **Step 2: Admin**

Update import:

```python
from .models import PolicyCategory, Policy, PolicyEvent
```

Register:

```python
@admin.register(PolicyEvent)
class PolicyEventAdmin(admin.ModelAdmin):
    list_display = ('id', 'get_title_vi', 'category', 'date')
    list_filter = ('category', 'date')
    search_fields = ('id',)
    filter_horizontal = ('related_policies',)
    ordering = ('-date',)

    @admin.display(description='Title (VI)')
    def get_title_vi(self, obj):
        return obj.title.get('vi', '') if isinstance(obj.title, dict) else ''
```

### Task 2.3: Add API endpoint

**Files:**
- Modify: `backend/policies/views.py`
- Modify: `backend/policies/urls.py`

- [ ] **Step 1: View**

Update imports:

```python
from .models import PolicyCategory, Policy, PolicyEvent
from .serializers import PolicyCategorySerializer, PolicySerializer, PolicyEventSerializer
```

Add view:

```python
class PolicyEventListView(ListAPIView):
    """GET /api/v1/policies/events/ - policy timeline events, cached 1h."""
    serializer_class = PolicyEventSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    def get_queryset(self):
        queryset = PolicyEvent.objects.select_related('category').prefetch_related('related_policies').all()
        category = self.request.query_params.get('category')
        policy = self.request.query_params.get('policy')
        if category:
            queryset = queryset.filter(category_id=category)
        if policy:
            queryset = queryset.filter(related_policies__id=policy)
        return queryset.distinct()

    @method_decorator(cache_page(3600, key_prefix='policy_events'))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)


class PolicyEventDetailView(RetrieveAPIView):
    """GET /api/v1/policies/events/{id}/ - single policy event, cached 1h."""
    queryset = PolicyEvent.objects.select_related('category').prefetch_related('related_policies').all()
    serializer_class = PolicyEventSerializer
    permission_classes = [AllowAny]

    @method_decorator(cache_page(3600, key_prefix='policy_events'))
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)
```

- [ ] **Step 2: URL**

Update imports:

```python
from .views import PolicyListView, PolicyDetailView, PolicyCategoryListView, PolicyEventListView, PolicyEventDetailView
```

Add route before `<str:pk>/`:

```python
path('events/', PolicyEventListView.as_view(), name='policy-event-list'),
path('events/<str:pk>/', PolicyEventDetailView.as_view(), name='policy-event-detail'),
```

### Task 2.4: Extend import command without breaking existing import

**Files:**
- Modify: `backend/policies/management/commands/import_policies.py`

- [ ] **Step 1: Add model import**

```python
from policies.models import PolicyCategory, Policy, PolicyEvent
```

- [ ] **Step 2: Add flag**

In `add_arguments`:

```python
parser.add_argument(
    '--skip-events',
    action='store_true',
    help='Import only categories and policies; leave policy events unchanged.',
)
```

- [ ] **Step 3: Read events**

After `policies = data.get('policies', [])`:

```python
events = data.get('events', [])
```

Change loading log to include events only when not skipped:

```python
if options['skip_events']:
    self.stdout.write(f'Loading {len(categories)} categories and {len(policies)} policies...')
else:
    self.stdout.write(f'Loading {len(categories)} categories, {len(policies)} policies and {len(events)} events...')
```

- [ ] **Step 4: Upsert events after policies**

Inside the transaction after policy loop:

```python
event_created = 0
event_updated = 0
event_missing_relations = []
if not options['skip_events']:
    for event in events:
        obj, created = PolicyEvent.objects.update_or_create(
            id=event['id'],
            defaults={
                'category_id': event['category_code'],
                'date': event['date'],
                'title': event['title'],
                'description': event['description'],
                'source_url': event['source_url'],
            },
        )
        related_ids = event.get('related_policies', [])
        related = list(Policy.objects.filter(id__in=related_ids))
        found_ids = {p.id for p in related}
        missing_ids = [pid for pid in related_ids if pid not in found_ids]
        for missing_id in missing_ids:
            event_missing_relations.append((event['id'], missing_id))
        obj.related_policies.set(related)
        if created:
            event_created += 1
        else:
            event_updated += 1
```

- [ ] **Step 5: Print backward-compatible summary**

After existing success output, add:

```python
if not options['skip_events']:
    self.stdout.write(self.style.SUCCESS(
        f'Events:     {event_created} created, {event_updated} updated'
    ))
    for event_id, policy_id in event_missing_relations:
        self.stderr.write(self.style.WARNING(
            f'Event {event_id}: related policy not found: {policy_id}'
        ))
```

### Task 2.5: Backend verification

**Files:** none.

- [ ] **Step 1: Run migrations**

Run:

```powershell
cd backend
python manage.py migrate
```

Expected: migrations apply successfully.

- [ ] **Step 2: Run import with events**

Run:

```powershell
cd backend
python manage.py import_policies --fixture policies/fixtures/policies.json
```

Expected: command reports categories, policies, and events imported. Existing 46 original policy IDs remain present.

- [ ] **Step 3: Run import without events**

Run:

```powershell
cd backend
python manage.py import_policies --fixture policies/fixtures/policies.json --skip-events
```

Expected: command reports only categories and policies and does not error.

---

## Phase 3: Frontend Events Display

### Task 3.1: Add event types and API hooks

**Files:**
- Modify: `frontend/src/lib/policyTimeline/types.ts`
- Modify: `frontend/src/lib/api/policies.ts`
- Modify: `frontend/src/lib/hooks/usePolicies.ts`

- [ ] **Step 1: Add type**

In `types.ts`:

```typescript
export interface PolicyEvent {
    id: string;
    category: PolicyCategory;
    date: string;
    title: Record<Language, string>;
    description: Record<Language, string>;
    source_url: string;
    related_policies: string[];
}
```

- [ ] **Step 2: Add fetcher**

In `api/policies.ts`:

```typescript
import type { PolicyEntry, PolicyCategoryConfig, PolicyEvent } from '../policyTimeline/types'
```

Add:

```typescript
export async function fetchPolicyEvents(): Promise<PolicyEvent[]> {
    const response = await apiClient.get('/policies/events/')
    return response.data
}
```

- [ ] **Step 3: Add hook**

In `usePolicies.ts`:

```typescript
import { fetchPolicies, fetchPolicyCategories, fetchPolicyEvents } from '../api/policies'
import type { PolicyEntry, PolicyCategoryConfig, PolicyEvent } from '../policyTimeline/types'
```

Add:

```typescript
export function usePolicyEvents() {
    return useQuery<PolicyEvent[]>({
        queryKey: ['policy-events'],
        queryFn: fetchPolicyEvents,
        staleTime: 1000 * 60 * 60,
        gcTime: 1000 * 60 * 60 * 2,
    })
}
```

### Task 3.2: Render events without replacing policy timeline

**Files:**
- Modify: `frontend/src/pages/PolicyPage.tsx`
- Modify or create: `frontend/src/components/policy/PolicyEventList.tsx`

- [ ] **Step 1: Create event list component**

Create `frontend/src/components/policy/PolicyEventList.tsx`:

```tsx
import { ExternalLink } from "lucide-react";
import type { PolicyCategoryConfig, PolicyEntry, PolicyEvent } from "../../lib/policyTimeline/types";
import { getCategoryConfig } from "../../lib/policyTimeline/helpers";
import { useLanguageStore } from "../../lib/store/languageStore";

interface PolicyEventListProps {
    events: PolicyEvent[];
    policiesById: Map<string, PolicyEntry>;
    categories: PolicyCategoryConfig[];
    onSelectPolicy: (policy: PolicyEntry) => void;
}

export function PolicyEventList({ events, policiesById, categories, onSelectPolicy }: PolicyEventListProps) {
    const language = useLanguageStore((s) => s.language);

    if (events.length === 0) {
        return null;
    }

    return (
        <section className="mt-6 border-t border-[#2a2a2a] pt-4">
            <div className="mb-3 text-[11px] text-[#ffb800] font-bold uppercase tracking-wide">
                {language === "vi" ? "Mốc chính sách" : language === "en" ? "Policy milestones" : "政策事件"}
            </div>
            <div className="space-y-2">
                {events.slice(0, 20).map((event) => {
                    const cat = getCategoryConfig(event.category, categories);
                    return (
                        <article key={event.id} className="border border-[#2a2a2a] bg-[#111111] p-3">
                            <div className="flex items-start gap-2">
                                <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: cat?.color }} />
                                <div className="min-w-0 flex-1">
                                    <div className="font-mono text-[11px] text-[#8f8f8f]">{event.date}</div>
                                    <div className="mt-1 text-sm font-bold text-[#f1f1f1] leading-tight">
                                        {event.title[language]}
                                    </div>
                                    <p className="mt-1 text-xs text-[#c0c0c0] line-clamp-3 leading-[18px]">
                                        {event.description[language]}
                                    </p>
                                    <div className="mt-2 flex flex-wrap gap-1.5">
                                        {event.related_policies.map((id) => {
                                            const policy = policiesById.get(id);
                                            if (!policy) return null;
                                            return (
                                                <button
                                                    key={id}
                                                    onClick={() => onSelectPolicy(policy)}
                                                    className="border border-[#333] px-2 py-0.5 text-[11px] text-[#ffdca1] hover:border-[#ffdca1] cursor-pointer"
                                                >
                                                    {id}
                                                </button>
                                            );
                                        })}
                                        <a
                                            href={event.source_url}
                                            target="_blank"
                                            rel="noreferrer"
                                            className="inline-flex items-center gap-1 border border-[#333] px-2 py-0.5 text-[11px] text-[#8f8f8f] hover:text-[#ffdca1]"
                                        >
                                            <ExternalLink className="h-3 w-3" />
                                            source
                                        </a>
                                    </div>
                                </div>
                            </div>
                        </article>
                    );
                })}
            </div>
        </section>
    );
}
```

- [ ] **Step 2: Fetch and filter events in PolicyPage**

Update imports:

```tsx
import { usePolicies, usePolicyCategories, usePolicyEvents } from "../lib/hooks/usePolicies";
import { PolicyEventList } from "../components/policy/PolicyEventList";
```

Inside `PolicyPage`:

```tsx
const { data: events = [], isLoading: eventsLoading, error: eventsError } = usePolicyEvents();
```

Update loading:

```tsx
if (policiesLoading || categoriesLoading) {
    return <PolicyLoadingState />;
}
```

Do not block the page if events are still loading or fail. The policy list should remain usable without milestones.

Update error handling:

```tsx
if (policiesError) {
    return <PolicyErrorState message={policiesError instanceof Error ? policiesError.message : 'Failed to load policies'} />;
}
```

Add memos:

```tsx
const policiesById = useMemo(() => {
    return new Map(policies.map((p) => [p.id, p]));
}, [policies]);

const filteredEvents = useMemo(() => {
    if (eventsLoading || eventsError) {
        return [];
    }
    return events
        .filter((event) => selectedCategory === 'all' || event.category === selectedCategory)
        .sort((a, b) => b.date.localeCompare(a.date));
}, [events, eventsLoading, eventsError, selectedCategory]);
```

Render below `PolicyTimeline`:

```tsx
<PolicyEventList
    events={filteredEvents}
    policiesById={policiesById}
    categories={categories}
    onSelectPolicy={(p) => setSelectedPolicyId(p.id)}
/>
```

### Task 3.3: Frontend verification

**Files:** none.

- [ ] **Step 1: Typecheck/build**

Run:

```powershell
cd frontend
npm run build
```

Expected: build completes with no TypeScript errors.

- [ ] **Step 2: Manual UI check**

Run the local stack and open `/policy`. Verify:

```text
Policies still render.
Category filter affects both policies and events.
Event source links open in a new tab.
Related policy chips select the policy detail view.
Mobile layout does not overlap text.
```

---

## Phase 4: Export Script Safety

### Task 4.1: Prevent export script from dropping events

**Files:**
- Modify: `frontend/scripts/export-policies.mjs`
- Optional Modify: `frontend/src/lib/policyTimeline/data.ts`

- [ ] **Step 1: Choose one strategy**

Preferred strategy for this repo state:

```text
Backend fixture becomes source-of-truth for backend import.
Do not run frontend/scripts/export-policies.mjs for production fixture after events are added unless script is updated to preserve events.
```

- [ ] **Step 2: Add a protective warning or preserve existing events**

If keeping the script, change it so it reads the existing fixture and preserves `events`:

```javascript
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'fs';
```

Before `const fixture = ...`:

```javascript
const existingPath = resolve(ROOT, 'backend/policies/fixtures/policies.json');
const existing = existsSync(existingPath)
    ? JSON.parse(readFileSync(existingPath, 'utf-8'))
    : {};
const fixture = { categories, policies, events: existing.events || [] };
```

Replace the existing `const fixture = { categories, policies };`.

- [ ] **Step 3: Verify export preserves events**

Run:

```powershell
node --import tsx frontend/scripts/export-policies.mjs
```

Then rerun Task 1.4 validation and confirm event count did not become zero.

---

## Phase 5: Final Verification Before Any VPS Sync

### Task 5.1: Local verification suite

**Files:** none.

- [ ] **Step 1: Backend checks**

Run:

```powershell
cd backend
python manage.py check
python manage.py import_policies --fixture policies/fixtures/policies.json
```

Expected: both pass.

- [ ] **Step 2: Frontend build**

Run:

```powershell
cd frontend
npm run build
```

Expected: build passes.

- [ ] **Step 3: Count DB records locally**

Run:

```powershell
cd backend
python manage.py shell -c "from policies.models import PolicyCategory, Policy, PolicyEvent; print(PolicyCategory.objects.count(), Policy.objects.count(), PolicyEvent.objects.count())"
```

Expected:

```text
7 <46 plus promoted policies> <kept events count>
```

Do not sync VPS until this count matches the normalized fixture decisions.

### Task 5.2: Official source QA checklist

**Files:**
- Modify: `backend/policies/fixtures/policies.json`

- [ ] **Step 1: Use verified primary/official sources for high-impact promoted policies**

Source QA verified these URLs and decisions:

```text
e17 -> p56 promote:
https://tulieuvankien.dangcongsan.vn/van-ban-cua-dang/nghi-quyet-so-10-nq-tw-ngay-08-6-2026-cua-bo-chinh-tri-ve-phat-trien-kinh-te-co-von-dau-tu-nuoc-ngoai.html

e2 -> p47 promote:
https://vanban.chinhphu.vn/?docid=218107&pageid=27160
https://xaydungchinhsach.chinhphu.vn/tu-01-7-chinh-phu-tang-luong-co-so-119260517100243881.htm

e15 -> p55 promote:
https://vanban.chinhphu.vn/?docid=218598&pageid=27160

e16 -> p21 merge:
https://vanban.chinhphu.vn/?docid=218605&pageid=27160

e63 -> p64 promote:
https://vanban.chinhphu.vn/?docid=213388&pageid=27160

e64 -> p65 promote:
https://vanban.chinhphu.vn/?docid=213249&pageid=27160

e67 -> p66 promote:
https://vanban.chinhphu.vn/?classid=1&docid=212489&orggroupid=1&pageid=27160
```

All seven were high confidence. Only `e16` remains merge rather than promote.

### Task 5.3: Production-sync gate

**Files:** none.

- [ ] **Step 1: Explicitly stop before VPS deploy**

This plan intentionally does not deploy to `ubuntu@23.142.84.61`.

- [ ] **Step 2: Prepare deploy note only after user approval**

Before a future VPS sync, prepare:

```text
local fixture SHA256
local category/policy/event counts
migration list
import command to run
rollback plan: --skip-events plus DB backup restore
```

---

## Subagent Work Packages

Use subagents for read/report first, not concurrent edits to the same fixture.

### Package A: Data Normalization

Goal: produce final `p47+` mapping, remove/keep event list, and data corrections. No file edits.

### Package B: Backend Implementation

Goal: implement model/migration/import/API after plan approval. Owns only `backend/policies/*`.

### Package C: Frontend Implementation

Goal: implement event fetching and display. Owns only `frontend/src/lib/api/policies.ts`, `frontend/src/lib/hooks/usePolicies.ts`, `frontend/src/lib/policyTimeline/types.ts`, `frontend/src/components/policy/*`, and `frontend/src/pages/PolicyPage.tsx`.

### Package D: Source QA

Goal: verify promoted candidates with official/primary sources and mark low-confidence items before fixture edits. Initial source QA completed for `e17`, `e2`, `e15`, `e16`, `e63`, `e64`, and `e67`; all are high-confidence, with `e16` still classified as merge.

---

## Self-Review

- Spec coverage: plan covers fixture audit decisions, model/API/importer/frontend, export script risk, local verification, and no VPS deploy.
- Backward compatibility: `--skip-events` keeps category/policy import path available; event import happens after policy upsert.
- Shared-state risk: fixture edits are intentionally sequential; subagents should not concurrently edit `policies.json`.
- Source QA: `e17` is now verified high-confidence from the official Party document portal and should be promoted as `p56`.
