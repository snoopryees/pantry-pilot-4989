import { useNavigate } from 'react-router'
import BottomSheet from '../components/BottomSheet'
import Button from '../components/Button'
import { checkIn } from '../data/mock'

// 07 Check-in. Used/tossed answers will feed replanning and the per-household expiry learning.
export default function CheckInSheet() {
  const navigate = useNavigate()
  const close = () => navigate('/app/meals')

  return (
    <BottomSheet open onClose={close} labelledBy="checkin-title">
      <p className="text-sm font-medium text-ink-muted">Quick check-in</p>
      <h2 id="checkin-title" className="mt-2 text-2xl font-bold">
        {checkIn.question}
      </h2>
      <p className="mt-2 text-sm text-ink-muted">{checkIn.detail}</p>
      <div className="mt-4 flex flex-col gap-3">
        <Button onClick={close}>Yes, used it</Button>
        <Button variant="secondary" onClick={close}>
          Tossed it
        </Button>
        <Button variant="secondary" onClick={close}>
          Still have some
        </Button>
      </div>
      <p className="mt-4 text-xs text-ink-muted">
        Tossed items teach PantryPilot to shorten estimates for your home.
      </p>
    </BottomSheet>
  )
}
