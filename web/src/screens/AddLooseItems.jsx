import Button from '../components/Button'
import ItemRow from '../components/ItemRow'
import { BackLink, PageHeader, Screen, SectionTitle } from '../components/Screen'
import { detections, looseItems } from '../data/mock'

// Detection boxes in mock data use the wireframe's 350×250 photo frame.
const FRAME = { w: 350, h: 250 }
const pct = (v, total) => `${(v / total) * 100}%`

// 04 Add loose items (grocery detector output)
export default function AddLooseItems() {
  return (
    <Screen>
      <BackLink />
      <PageHeader
        title="Add loose items"
        subtitle="Take a top-view photo so we can catch produce and meat without a UPC."
      />

      <div className="relative aspect-[350/250] w-full overflow-hidden rounded-card bg-neutral-bg">
        <span className="absolute top-3 left-3 text-xs text-ink-muted">Top-view haul photo</span>
        {detections.map(({ id, label, confidence, box }) => (
          <div
            key={id}
            className="absolute rounded-md border-2 border-primary"
            style={{
              left: pct(box.x, FRAME.w),
              top: pct(box.y, FRAME.h),
              width: pct(box.w, FRAME.w),
              height: pct(box.h, FRAME.h),
            }}
          >
            <span className="absolute -top-5 left-0 rounded bg-primary px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap text-white">
              {label} {confidence.toFixed(2)}
            </span>
          </div>
        ))}
      </div>

      <SectionTitle>Found {looseItems.length} items without a UPC</SectionTitle>
      <ul className="flex flex-col gap-2">
        {looseItems.map((item) => (
          <li key={item.id}>
            <ItemRow {...item} />
          </li>
        ))}
      </ul>

      <div className="mt-auto flex flex-col gap-3 pt-8">
        <Button to="/app/pantry">Add to pantry</Button>
        <Button variant="secondary">Retake photo</Button>
      </div>
    </Screen>
  )
}
