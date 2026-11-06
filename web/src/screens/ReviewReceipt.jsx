import { useLocation } from 'react-router'
import Button from '../components/Button'
import ItemRow from '../components/ItemRow'
import { BackLink, PageHeader, Screen, SectionTitle } from '../components/Screen'
import { receiptResult } from '../data/mock'

// 03 Review receipt
export default function ReviewReceipt() {
  const { state } = useLocation()
  const receipt = state?.receipt ?? receiptResult

  return (
    <Screen>
      <BackLink to="/app/scan" />
      <PageHeader
        title="Review receipt"
        subtitle={`${receipt.store} · ${receipt.date} · ${receipt.itemsRead} items read`}
      />

      <div className="rounded-card bg-soon-bg p-4">
        <p className="font-semibold">{receipt.needsReview.length} items need a quick look</p>
        <p className="mt-1 text-sm text-ink-muted">
          One product code wasn&apos;t in Open Food Facts, and two items spoil fast.
        </p>
      </div>

      <SectionTitle>Needs a look</SectionTitle>
      <ul className="flex flex-col gap-2">
        {receipt.needsReview.map((item) => (
          <li key={item.id}>
            <ItemRow {...item} onClick={() => {}} />
          </li>
        ))}
      </ul>

      <SectionTitle>Matched by UPC ({receipt.matched.length + receipt.moreMatched})</SectionTitle>
      <ul className="flex flex-col gap-2">
        {receipt.matched.map((item) => (
          <li key={item.id}>
            <ItemRow {...item} />
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-ink-muted">+ {receipt.moreMatched} more items</p>

      <div className="mt-auto flex flex-col gap-3 pt-8">
        <Button to="/app/pantry">Add {receipt.itemsRead} items to pantry</Button>
        <Button to="/app/scan/loose" variant="secondary">
          Add loose items
        </Button>
      </div>
    </Screen>
  )
}
