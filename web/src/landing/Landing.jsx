// Landing page (Figma page "Landing page": desktop 1440 + mobile 390 frames).
// Mobile-first; `lg:` classes switch to the desktop layout.
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { AppIconSmall, LockupCompact, LogoMark, LogoMarkReversed } from '../components/Brand'
import Button from '../components/Button'
import PhoneMockup from '../components/PhoneMockup'
import QrCode from '../components/QrCode'
import TabBar from '../components/TabBar'
import { isStandalone, useInstallPrompt } from '../lib/install'
import Home from '../screens/Home'
import MealPlan from '../screens/MealPlan'
import Pantry from '../screens/Pantry'
import ScanReceipt from '../screens/ScanReceipt'

const APP_URL = '/app/welcome'
const REPO_URL = 'https://github.com/snoopryees/pantry-pilot-4989'
const FIGMA_URL = 'https://www.figma.com/design/peeNod0Dad1yoZXPdeTokI/PantryPilot-Wireframes'

const NAV_LINKS = [
  { href: '#how-it-works', label: 'How it works' },
  { href: '#features', label: 'Features' },
  { href: '#faq', label: 'FAQ' },
]

export default function Landing() {
  const navigate = useNavigate()
  const { install } = useInstallPrompt()

  // An installed app should never show the marketing page.
  useEffect(() => {
    if (isStandalone()) navigate('/app', { replace: true })
  }, [navigate])

  return (
    <div className="bg-canvas text-ink">
      <Nav />
      <InstallBanner onInstall={install} />
      <main>
        <Hero onInstall={install} />
        <Stats />
        <HowItWorks />
        <Install />
        <Features />
        <MeetCopilot />
        <Cta onInstall={install} />
        <Faq />
      </main>
      <Footer />
    </div>
  )
}

/* ---------------------------------------------------------------- shared bits */

const container = 'mx-auto w-full max-w-[1440px] px-5 lg:px-20'

function H2({ children, className = '' }) {
  return (
    <h2
      className={`font-display text-[32px] leading-[1.12] font-semibold lg:text-[40px] ${className}`}
    >
      {children}
    </h2>
  )
}

function Eyebrow({ children, className = '' }) {
  return (
    <p className={`text-[13px] font-bold tracking-wide text-primary uppercase ${className}`}>
      {children}
    </p>
  )
}

function IconTile({ icon, size = 36, iconSize = 18, radius = 10 }) {
  return (
    <span
      className="grid shrink-0 place-items-center bg-primary-soft"
      style={{ width: size, height: size, borderRadius: radius }}
    >
      <img src={`/icons/${icon}.svg`} alt="" width={iconSize} height={iconSize} />
    </span>
  )
}

/* ---------------------------------------------------------------- nav */

function Nav() {
  const [open, setOpen] = useState(false)
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-surface">
      <div className={`${container} flex items-center justify-between py-3 lg:py-5`}>
        <Link to="/" aria-label="Pantry Pilot home">
          <span className="lg:hidden">
            <LockupCompact size={32} />
          </span>
          <span className="hidden lg:inline">
            <LockupCompact size={40} />
          </span>
        </Link>

        <nav aria-label="Landing" className="hidden items-center gap-9 lg:flex">
          {NAV_LINKS.map((l) => (
            <a key={l.href} href={l.href} className="text-base font-medium hover:text-primary">
              {l.label}
            </a>
          ))}
          <Button href="#install" className="w-auto!">
            Get the app
          </Button>
        </nav>

        <button
          type="button"
          className="grid size-10 place-items-center lg:hidden"
          aria-label={open ? 'Close menu' : 'Open menu'}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          <img src="/icons/menu.svg" alt="" width={22} height={22} />
        </button>
      </div>

      {open && (
        <nav aria-label="Landing" className="border-t border-line px-5 py-3 lg:hidden">
          <ul className="flex flex-col">
            {[...NAV_LINKS, { href: '#install', label: 'Get the app' }].map((l) => (
              <li key={l.href}>
                <a
                  href={l.href}
                  onClick={() => setOpen(false)}
                  className="block py-2.5 text-base font-medium"
                >
                  {l.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </header>
  )
}

function InstallBanner({ onInstall }) {
  const [hidden, setHidden] = useState(() => {
    try {
      return sessionStorage.getItem('pp-install-banner') === 'dismissed'
    } catch {
      return false
    }
  })
  if (hidden) return null

  function dismiss() {
    setHidden(true)
    try {
      sessionStorage.setItem('pp-install-banner', 'dismissed')
    } catch {
      /* storage blocked: banner just comes back next visit */
    }
  }

  return (
    <div className="flex items-center gap-2.5 border-b border-line bg-surface px-4 py-2.5 lg:hidden">
      <AppIconSmall size={38.4} />
      <div className="flex min-w-0 flex-1 flex-col gap-px">
        <p className="truncate text-sm font-semibold">Install Pantry Pilot</p>
        <p className="truncate text-xs text-ink-soft">Add to Home Screen for reminders</p>
      </div>
      <button
        type="button"
        onClick={onInstall}
        className="rounded-button bg-primary px-3.5 py-2 text-base font-semibold text-white"
      >
        Install
      </button>
      <button
        type="button"
        onClick={dismiss}
        aria-label="Dismiss"
        className="px-1 text-lg font-medium text-ink-soft"
      >
        ×
      </button>
    </div>
  )
}

/* ---------------------------------------------------------------- hero */

function Hero({ onInstall }) {
  return (
    <section
      className={`${container} flex flex-col gap-5 py-8 lg:flex-row lg:items-center lg:justify-between lg:gap-16 lg:py-18`}
    >
      <div className="flex flex-col items-start gap-5 lg:max-w-[656px] lg:gap-6">
        <p className="rounded-full bg-primary-soft px-3 py-[5px] text-[13px] font-semibold text-primary lg:px-3.5 lg:py-1.5 lg:text-sm">
          AI meal planning for real grocery hauls
        </p>
        <h1 className="font-display text-[38px] leading-[1.12] font-semibold lg:text-[64px] lg:leading-[1.1]">
          Turn your grocery receipt into a week of meals.
        </h1>
        <p className="text-base leading-normal text-ink-soft lg:text-xl">
          Snap a receipt and Pantry Pilot tracks what you bought, estimates when it expires, and
          plans meals that use the soonest-expiring food first.
        </p>

        {/* Mobile CTAs */}
        <div className="flex w-full flex-col gap-2.5 lg:hidden">
          <Button onClick={onInstall}>Add to Home Screen</Button>
          <Button href="#install" variant="secondary">
            How to install
          </Button>
        </div>
        {/* Desktop CTAs */}
        <div className="hidden gap-3 lg:flex">
          <Button to={APP_URL} className="w-auto!">
            Open the web app
          </Button>
          <Button href="#install" variant="secondary" className="w-auto!">
            How to install
          </Button>
        </div>

        <p className="flex items-center gap-2 text-[13px] font-medium text-ink-soft lg:gap-2.5 lg:text-sm">
          <span className="lg:hidden">
            <AppIconSmall size={25.6} />
          </span>
          <span className="hidden lg:inline">
            <AppIconSmall size={32} />
          </span>
          <span className="lg:hidden">Free · no app store needed</span>
          <span className="hidden lg:inline">
            Free · installs from your browser, no app store needed
          </span>
        </p>
      </div>

      <HeroVisual />
    </section>
  )
}

function HeroVisual() {
  return (
    <>
      {/* Mobile (Figma 350×460) */}
      <div className="relative h-[460px] w-full overflow-hidden rounded-[28px] bg-primary lg:hidden">
        <LogoMarkReversed
          faded
          width={360}
          className="absolute top-[170px] -left-[90px] max-w-none"
        />
        <div className="absolute top-6 left-1/2 -translate-x-1/2">
          <PhoneMockup scale={0.5}>
            <Home demo />
            <TabBar active="home" />
          </PhoneMockup>
        </div>
        <FloatingCard className="top-[360px] left-3.5" />
      </div>

      {/* Desktop (Figma 560×640) */}
      <div className="relative hidden h-[640px] w-[560px] shrink-0 overflow-hidden rounded-[32px] bg-primary lg:block">
        <LogoMarkReversed
          faded
          width={520}
          className="absolute top-[230px] -left-[120px] max-w-none"
        />
        <div className="absolute top-9 left-1/2 -translate-x-1/2">
          <PhoneMockup scale={0.651}>
            <Home demo />
            <TabBar active="home" />
          </PhoneMockup>
        </div>
        <FloatingCard large className="top-[470px] left-6" />
      </div>
    </>
  )
}

function FloatingCard({ large = false, className = '' }) {
  return (
    <div
      className={`absolute flex items-center rounded-[14px] bg-surface shadow-[0_6px_18px_rgba(0,0,0,0.18)] ${
        large ? 'gap-3 px-4 py-3.5' : 'gap-2.5 px-3 py-2.5'
      } ${className}`}
    >
      <AppIconSmall size={large ? 48 : 35.2} />
      <div className="flex flex-col gap-px whitespace-nowrap">
        <p className={`font-semibold ${large ? 'text-[15px]' : 'text-[13px]'}`}>
          Spinach expires tomorrow
        </p>
        <p className={`text-ink-soft ${large ? 'text-[13px]' : 'text-xs'}`}>
          Added to tonight: stir-fry
        </p>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- stats */

const STATS = [
  ['140 kg', 'of edible food is wasted by the average Canadian household each year'],
  ['$1,300+', 'is what that wasted food costs a household every year'],
  ['47%', 'of Toronto household food waste is avoidable'],
]

function Stats() {
  return (
    <section className="bg-primary text-white">
      <div className={`${container} flex flex-col gap-6 py-10 lg:gap-6 lg:py-14`}>
        <dl className="flex flex-col gap-6 lg:grid lg:grid-cols-3 lg:gap-10">
          {STATS.map(([value, label]) => (
            <div key={value} className="flex flex-col gap-1">
              <dt className="font-display text-[40px] leading-[1.12] font-semibold lg:text-[56px]">
                {value}
              </dt>
              <dd className="text-[15px] leading-normal text-on-primary-muted lg:text-base">
                {label}
              </dd>
            </div>
          ))}
        </dl>
        <p className="text-xs font-medium text-on-primary-subtle">
          Sources: Love Food Hate Waste Canada; City of Toronto
        </p>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- how it works */

const STEPS = [
  {
    title: 'Snap the receipt',
    body: 'We read every UPC and look it up in Open Food Facts. Loose produce? Add a quick top-view photo.',
    screen: <ScanReceipt />,
    dark: true,
  },
  {
    title: 'See what expires',
    body: 'Each item gets a best-before estimate. For fast-spoiling food, we ask for the package date.',
    screen: (
      <>
        <Pantry demo />
        <TabBar active="pantry" />
      </>
    ),
  },
  {
    title: 'Cook it first',
    body: 'Your weekly plan uses the soonest-expiring food first, and replans when plans change.',
    screen: (
      <>
        <MealPlan />
        <TabBar active="meals" />
      </>
    ),
  },
]

function HowItWorks() {
  return (
    <section id="how-it-works" className="scroll-mt-20">
      <div className={`${container} py-12 lg:py-22`}>
        <div className="flex flex-col gap-5 lg:items-center lg:text-center">
          <H2>How it works</H2>
          <p className="text-base text-ink-soft lg:text-lg">Three steps from checkout to dinner.</p>
        </div>
        <ol className="mt-5 grid gap-5 lg:mt-10 lg:grid-cols-3 lg:gap-6">
          {STEPS.map((step, i) => (
            <li
              key={step.title}
              className="flex flex-col gap-3 rounded-[20px] border border-line bg-surface p-5"
            >
              <div className="flex justify-center rounded-[14px] bg-primary-soft py-[18px]">
                <PhoneMockup scale={0.42} dark={step.dark}>
                  {step.screen}
                </PhoneMockup>
              </div>
              <div className="flex items-center gap-2.5">
                <span className="grid size-[30px] shrink-0 place-items-center rounded-full bg-primary text-sm font-bold text-white">
                  {i + 1}
                </span>
                <h3 className="font-display text-[22px] leading-[1.12] font-semibold">
                  {step.title}
                </h3>
              </div>
              <p className="text-[15px] leading-normal text-ink-soft">{step.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- install */

const PLATFORMS = [
  {
    name: 'iPhone · Safari',
    steps: [
      ['share', '1. Tap Share', 'The square-and-arrow button.'],
      ['add-square', '2. Tap "Add to Home Screen"', 'It appears next to your apps.'],
      ['bell-install', '3. Allow notifications', 'For expiry reminders (iOS 16.4+).'],
    ],
  },
  {
    name: 'Android · Chrome',
    steps: [
      ['download', '1. Tap "Install app"', 'From the prompt or the three-dot menu.'],
      ['check-circle', '2. Confirm Install', 'It is added to your app drawer.'],
      ['bell-install', '3. Allow notifications', 'So we can remind you in time.'],
    ],
  },
]

function Install() {
  return (
    <section id="install" className="scroll-mt-20 bg-primary-soft">
      <div className={`${container} flex flex-col gap-4 py-12 lg:gap-5 lg:py-22`}>
        <Eyebrow>No app store needed</Eyebrow>
        <h2 className="font-display text-[30px] leading-[1.12] font-semibold lg:max-w-[836px] lg:text-[40px]">
          Install in seconds, right from your browser
        </h2>
        <p className="text-base leading-normal text-ink-soft lg:max-w-[836px] lg:text-lg">
          Pantry Pilot is a progressive web app. Add it to your home screen and it opens full-screen
          like any other app.
        </p>

        <div className="mt-2 grid gap-4 lg:mt-5 lg:grid-cols-3 lg:gap-6">
          {PLATFORMS.map((p) => (
            <div
              key={p.name}
              className="flex flex-col gap-3.5 rounded-[20px] border border-line bg-surface p-5"
            >
              <h3 className="flex items-center gap-2 font-display text-xl leading-[1.12] font-semibold">
                <img src="/icons/phone.svg" alt="" width={20} height={20} />
                {p.name}
              </h3>
              <ol className="flex flex-col gap-3.5">
                {p.steps.map(([icon, title, desc]) => (
                  <li key={title} className="flex items-start gap-3">
                    <IconTile icon={icon} />
                    <div className="flex flex-col gap-0.5">
                      <p className="text-[15px] font-semibold">{title}</p>
                      <p className="text-[13px] leading-normal text-ink-soft">{desc}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          ))}

          {/* Desktop only: scan to open on a phone */}
          <div className="hidden flex-col items-center gap-3.5 rounded-[20px] border border-line bg-surface p-5 text-center lg:flex">
            <h3 className="font-display text-xl leading-[1.12] font-semibold">On a computer?</h3>
            <QrCode size={132} className="border border-line" />
            <p className="max-w-[220px] text-[13px] leading-normal text-ink-soft">
              Scan with your phone camera to open Pantry Pilot, then add it to your home screen.
            </p>
          </div>
        </div>

        <div className="flex items-start gap-3 rounded-[14px] bg-surface px-4 py-3.5 lg:items-center">
          <AppIconSmall size={32} />
          <p className="text-sm leading-normal">
            <span className="lg:hidden">
              Installing is what lets Pantry Pilot send &quot;use it soon&quot; reminders and
              check-ins.
            </span>
            <span className="hidden lg:inline">
              <strong className="font-semibold">Why install?</strong> A home-screen install is what
              lets Pantry Pilot send &quot;use it soon&quot; reminders and quick check-ins, and it
              opens straight to your pantry.
            </span>
          </p>
        </div>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- features */

const FEATURES = [
  [
    'receipt',
    'Reads UPC receipts',
    'Every product code is matched in Open Food Facts. Tested on Walmart receipts first.',
  ],
  [
    'camera',
    'Catches loose items',
    'A grocery detector spots produce and meat that have no barcode.',
  ],
  ['bell', 'Only asks when it matters', 'Package dates are requested for fast-spoiling food only.'],
  [
    'shield-check',
    'Recipes you can trust',
    'A rule-based checker makes sure every ingredient is in your pantry and filters allergens.',
  ],
  ['refresh', 'Learns your kitchen', 'Log what you used or tossed and your estimates get sharper.'],
  [
    'lock',
    'Private by default',
    'Store and payment details are stripped before anything reaches the AI.',
  ],
]

function Features() {
  return (
    <section id="features" className="scroll-mt-20 bg-surface">
      <div className={`${container} flex flex-col gap-4 py-12 lg:py-22`}>
        <H2>Smart where it counts</H2>
        <p className="text-base leading-normal text-ink-soft lg:text-lg">
          An AI agent that plans, checks its work and learns from your kitchen.
        </p>
        <ul className="mt-0 grid gap-4 lg:mt-6 lg:grid-cols-3 lg:gap-6">
          {FEATURES.map(([icon, title, body]) => (
            <li key={title} className="flex gap-3.5 rounded-card bg-canvas p-4 lg:flex-col lg:p-6">
              <IconTile icon={icon} size={40} iconSize={22} radius={12} />
              <div className="flex flex-col gap-1">
                <h3 className="font-display text-lg leading-[1.12] font-semibold">{title}</h3>
                <p className="text-sm leading-normal text-ink-soft">{body}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- meet your co-pilot */

function MeetCopilot() {
  return (
    <section>
      <div
        className={`${container} flex flex-col items-center gap-3.5 px-6 py-14 text-center lg:flex-row lg:gap-18 lg:px-40 lg:py-24 lg:text-left`}
      >
        <span className="lg:hidden">
          <LogoMark width={180} />
        </span>
        <span className="hidden shrink-0 lg:inline">
          <LogoMark width={300} />
        </span>
        <div className="flex flex-col items-center gap-3.5 lg:items-start">
          <Eyebrow>Meet your co-pilot</Eyebrow>
          <h2 className="font-display text-[28px] leading-[1.12] font-semibold lg:text-[40px]">
            Part robot, part sub sandwich, fully focused on dinner.
          </h2>
          <p className="text-base leading-normal text-ink-soft lg:text-lg">
            Pantry Pilot steers each meal toward the food that needs eating first, so the spinach
            gets cooked instead of composted.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- CTA */

function Cta({ onInstall }) {
  return (
    <section className={`${container} py-2 lg:py-6`}>
      <div className="flex flex-col gap-3.5 rounded-[24px] bg-primary px-6 py-7 text-white lg:flex-row lg:items-center lg:justify-between lg:rounded-[32px] lg:px-16 lg:py-14">
        <div className="flex flex-col items-start gap-3.5 lg:gap-4">
          <span className="lg:hidden">
            <LockupCompact size={32} reversed />
          </span>
          <span className="hidden lg:inline">
            <LockupCompact size={40} reversed />
          </span>
          <h2 className="font-display text-[32px] leading-[1.12] font-semibold lg:text-[48px] lg:leading-[1.1]">
            Ready for takeoff?
          </h2>
          <p className="text-[15px] leading-normal text-on-primary-muted lg:max-w-[460px] lg:text-lg">
            <span className="lg:hidden">
              Add Pantry Pilot to your home screen. Free, three taps, no app store.
            </span>
            <span className="hidden lg:inline">
              Open Pantry Pilot on your phone and add it to your home screen. Free, no app store.
            </span>
          </p>
        </div>

        {/* Mobile */}
        <div className="flex flex-col gap-3.5 lg:hidden">
          <Button variant="secondary" onClick={onInstall}>
            Add to Home Screen
          </Button>
          <p className="text-[13px] font-medium text-on-primary-muted">
            Works on iPhone (Safari) and Android (Chrome)
          </p>
        </div>

        {/* Desktop */}
        <div className="hidden items-center gap-5 lg:flex">
          <QrCode size={132} />
          <div className="flex flex-col items-start gap-3">
            <p className="text-base font-semibold">Scan to open on your phone</p>
            <p className="text-sm text-on-primary-muted">or visit the link on any device</p>
            <Button to={APP_URL} variant="secondary" className="w-auto!">
              Open the web app
            </Button>
          </div>
        </div>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- FAQ */

const FAQS = [
  [
    'Do I need the App Store or Google Play?',
    'No. Pantry Pilot is a progressive web app. Open it in Safari or Chrome and add it to your home screen.',
  ],
  [
    'Why add it to my home screen?',
    'On iPhone, web notifications only work for apps on the home screen. That is how we send expiry reminders.',
  ],
  [
    'Is it free?',
    'Yes. Pantry Pilot runs on free-tier AI models plus models we trained ourselves.',
  ],
  [
    'Which stores work?',
    'Any receipt that prints a UPC for each item. We are testing on Walmart receipts first.',
  ],
  [
    'Is the expiry date a guarantee?',
    "No. It's best-before guidance based on USDA FoodKeeper data, never a food-safety promise.",
  ],
  [
    'What happens to my receipts?',
    'Data stays local, and store and payment details are removed before any AI call.',
  ],
]

function Faq() {
  return (
    <section id="faq" className="scroll-mt-20">
      <div className={`${container} flex flex-col gap-3 py-12 lg:max-w-[1040px] lg:gap-4 lg:py-24`}>
        <h2 className="font-display text-[30px] leading-[1.12] font-semibold lg:mb-4 lg:text-center lg:text-[40px]">
          Questions, answered
        </h2>
        {FAQS.map(([q, a]) => (
          <FaqItem key={q} question={q} answer={a} />
        ))}
      </div>
    </section>
  )
}

function FaqItem({ question, answer }) {
  const [open, setOpen] = useState(true)
  return (
    <div className="rounded-[14px] border border-line bg-surface px-[18px] py-4">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between gap-4 text-left"
      >
        <span className="text-base font-semibold">{question}</span>
        <span aria-hidden className="text-xl font-medium text-primary">
          {open ? '–' : '+'}
        </span>
      </button>
      {open && <p className="mt-1.5 text-sm leading-normal text-ink-soft">{answer}</p>}
    </div>
  )
}

/* ---------------------------------------------------------------- footer */

function Footer() {
  return (
    <footer className="bg-primary-dark text-white">
      <div
        className={`${container} flex flex-col gap-3.5 py-8 lg:flex-row lg:items-center lg:justify-between lg:py-10`}
      >
        <span className="lg:hidden">
          <LockupCompact size={32} reversed />
        </span>
        <span className="hidden lg:inline">
          <LockupCompact size={40} reversed />
        </span>
        <p className="order-last text-[13px] font-medium text-on-primary-footer lg:order-none lg:text-sm">
          COMP 4989 · Group 2 · BCIT · 2026
        </p>
        <nav aria-label="Footer" className="flex gap-6 text-sm font-medium">
          <a href={REPO_URL} target="_blank" rel="noreferrer">
            Proposal
          </a>
          <a href={FIGMA_URL} target="_blank" rel="noreferrer">
            Prototype
          </a>
          <a href={`${REPO_URL}/issues`} target="_blank" rel="noreferrer">
            Contact
          </a>
        </nav>
      </div>
    </footer>
  )
}
