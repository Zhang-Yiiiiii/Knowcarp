// 未登录态默认首页：全屏锦鲤剪纸动画 + 视差 + 粒子/涟漪画布。
// 移植自 Claude Design handoff 原型「博学小鲤主页.dc.html」（DCLogic class -> 函数组件 + refs）。
// Ref: tmp/homepage-handoff/untitled/project/博学小鲤主页.dc.html

import { useEffect, useRef, type MouseEvent, type RefObject } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../features/auth/useAuth'

const GLYPH_CHARS = '知学问答智典籍鲤藏思'
const PARTICLE_DENSITY = 1
const PARALLAX_STRENGTH = 1
const GLYPH_PARTICLES = true

interface Particle {
  x: number
  y: number
  r: number
  vy: number
  vx: number
  phase: number
  tw: number
  gold: boolean
  life: number
}

interface Glyph {
  c: string
  x: number
  y: number
  s: number
  vy: number
  vx: number
  phase: number
  a: number
  maxA: number
}

interface Ripple {
  x: number
  y: number
  t: number
  max: number
  rings: number
}

function spawnParticle(w: number, h: number): Particle {
  // 偏向锦鲤所在的右侧生成，向左上漂散 —— 知识流
  const nearKoi = Math.random() < 0.6
  return {
    x: nearKoi ? w * (0.55 + Math.random() * 0.4) : Math.random() * w,
    y: h * (0.25 + Math.random() * 0.8),
    r: 0.8 + Math.random() * 2.2,
    vy: -(0.12 + Math.random() * 0.35),
    vx: -(0.02 + Math.random() * 0.14),
    phase: Math.random() * Math.PI * 2,
    tw: 0.4 + Math.random() * 0.8,
    gold: Math.random() < 0.14,
    life: 0.5 + Math.random() * 0.5,
  }
}

function spawnGlyph(w: number, h: number): Glyph {
  return {
    c: GLYPH_CHARS[Math.floor(Math.random() * GLYPH_CHARS.length)],
    x: w * (0.5 + Math.random() * 0.45),
    y: h * (0.3 + Math.random() * 0.75),
    s: 13 + Math.random() * 14,
    vy: -(0.1 + Math.random() * 0.2),
    vx: -(0.03 + Math.random() * 0.1),
    phase: Math.random() * Math.PI * 2,
    a: 0,
    maxA: 0.1 + Math.random() * 0.14,
  }
}

export function HomePage() {
  const { isAuthenticated } = useAuth()
  const navigate = useNavigate()

  const canvasRef = useRef<HTMLCanvasElement>(null)
  const koiRef = useRef<HTMLDivElement>(null)
  const mistARef = useRef<HTMLDivElement>(null)
  const mistBRef = useRef<HTMLDivElement>(null)
  const waveBackRef = useRef<HTMLDivElement>(null)
  const waveFrontRef = useRef<HTMLDivElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const cvs = canvasRef.current
    if (!cvs) return
    const ctx = cvs.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    let mx = 0
    let my = 0
    let cx = 0
    let cy = 0
    let particles: Particle[] = []
    let glyphs: Glyph[] = []
    let ripples: Ripple[] = []
    let lastAutoRipple = 0
    let raf = 0

    const resize = () => {
      cvs.width = window.innerWidth * dpr
      cvs.height = window.innerHeight * dpr
    }
    resize()
    window.addEventListener('resize', resize)

    const onMove = (e: globalThis.MouseEvent) => {
      mx = (e.clientX / window.innerWidth) * 2 - 1
      my = (e.clientY / window.innerHeight) * 2 - 1
    }
    window.addEventListener('mousemove', onMove)

    const addRipple = (x: number, y: number, big: boolean) => {
      ripples.push({ x, y, t: 0, max: big ? 240 : 150, rings: big ? 3 : 2 })
      if (ripples.length > 14) ripples.shift()
    }

    const onClick = (e: globalThis.MouseEvent) => addRipple(e.clientX, e.clientY, true)
    window.addEventListener('click', onClick)

    const setT = (ref: RefObject<HTMLDivElement | null>, x: number, y: number) => {
      if (ref.current) ref.current.style.transform = `translate3d(${x}px,${y}px,0)`
    }

    let prev = performance.now()
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop)
      const dt = Math.min((now - prev) / 16.7, 3)
      prev = now
      const w = window.innerWidth
      const h = window.innerHeight

      // ---- 视差 ----
      const s = PARALLAX_STRENGTH
      cx += (mx - cx) * 0.055 * dt
      cy += (my - cy) * 0.055 * dt
      setT(koiRef, cx * -26 * s, cy * -18 * s)
      setT(mistARef, cx * -44 * s, cy * -28 * s)
      setT(mistBRef, cx * 32 * s, cy * 20 * s)
      setT(waveBackRef, cx * -14 * s, cy * -6 * s)
      setT(waveFrontRef, cx * 26 * s, cy * 10 * s)
      setT(contentRef, cx * 10 * s, cy * 7 * s)

      // ---- 粒子数量随密度 ----
      const wantP = Math.round(70 * PARTICLE_DENSITY)
      const wantG = GLYPH_PARTICLES ? Math.round(9 * PARTICLE_DENSITY) : 0
      while (particles.length < wantP) particles.push(spawnParticle(w, h))
      if (particles.length > wantP) particles.length = wantP
      while (glyphs.length < wantG) glyphs.push(spawnGlyph(w, h))
      if (glyphs.length > wantG) glyphs.length = wantG

      // ---- 自动涟漪（锦鲤附近）----
      if (now - lastAutoRipple > 3800 + Math.random() * 1500) {
        lastAutoRipple = now
        addRipple(w * (0.62 + Math.random() * 0.22), h * (0.3 + Math.random() * 0.4), false)
      }

      // ---- 绘制 ----
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)

      const t = now / 1000
      for (const p of particles) {
        p.y += p.vy * dt
        p.x += (p.vx + Math.sin(t * p.tw + p.phase) * 0.12) * dt
        if (p.y < -10 || p.x < -10) Object.assign(p, spawnParticle(w, h), { y: h + 8 })
        const a = p.life * (0.35 + 0.3 * Math.sin(t * p.tw * 2 + p.phase))
        ctx.beginPath()
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
        ctx.fillStyle = p.gold ? `rgba(255, 110, 40,${a * 0.9})` : `rgba(255, 148, 78,${a})`
        ctx.fill()
      }

      ctx.textAlign = 'center'
      for (const g of glyphs) {
        g.y += g.vy * dt
        g.x += (g.vx + Math.sin(t * 0.6 + g.phase) * 0.08) * dt
        g.a = Math.min(g.a + 0.002 * dt, g.maxA)
        if (g.y < -30) Object.assign(g, spawnGlyph(w, h), { y: h + 20, a: 0 })
        ctx.font = `${g.s}px "Noto Serif SC", serif`
        ctx.fillStyle = `rgba(200, 116, 52,${g.a * (0.7 + 0.3 * Math.sin(t + g.phase))})`
        ctx.fillText(g.c, g.x, g.y)
      }

      // ---- 涟漪（水面透视椭圆）----
      ripples = ripples.filter((rp) => rp.t < 1.6)
      for (const rp of ripples) {
        rp.t += 0.011 * dt
        for (let i = 0; i < rp.rings; i++) {
          const lt = rp.t - i * 0.16
          if (lt <= 0) continue
          const r = lt * rp.max
          const alpha = Math.max(0, 0.42 * (1 - lt / 1.4))
          if (alpha <= 0) continue
          ctx.beginPath()
          ctx.ellipse(rp.x, rp.y, r, r * 0.42, 0, 0, Math.PI * 2)
          ctx.strokeStyle = `rgba(255, 140, 70,${alpha})`
          ctx.lineWidth = Math.max(0.6, 2 - lt)
          ctx.stroke()
        }
      }
    }
    raf = requestAnimationFrame(loop)

    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('click', onClick)
    }
  }, [])

  if (isAuthenticated) {
    return <Navigate to="/chat" replace />
  }

  const handleCta = (e: MouseEvent) => {
    e.preventDefault()
    navigate('/login')
  }

  return (
    <div className="home-page">
      <canvas ref={canvasRef} className="home-page__canvas" />

      <div ref={mistARef} className="home-page__mist home-page__mist--a">
        <div className="home-page__mist-glow home-page__mist-glow--a" />
      </div>
      <div ref={mistBRef} className="home-page__mist home-page__mist--b">
        <div className="home-page__mist-glow home-page__mist-glow--b" />
      </div>

      <div ref={koiRef} className="home-page__koi">
        <div className="home-page__koi-rise">
          <div className="home-page__koi-bob">
            <div className="home-page__koi-wrap">
              <div className="home-page__koi-glow" />
              <img
                src="/brand/koi-splash.png"
                alt="青花剪纸锦鲤"
                className="home-page__koi-img"
              />
            </div>
          </div>
        </div>
      </div>

      <div ref={waveBackRef} className="home-page__wave home-page__wave--back">
        <svg
          viewBox="0 0 1440 240"
          preserveAspectRatio="none"
          className="home-page__wave-svg home-page__wave-svg--back"
        >
          <path
            d="M0,120 C120,70 240,150 380,110 C520,70 600,150 760,115 C920,80 1010,155 1160,112 C1290,76 1370,130 1440,100 L1440,240 L0,240 Z"
            fill="#eef1f5"
          />
          <path
            d="M0,120 C120,70 240,150 380,110 C520,70 600,150 760,115 C920,80 1010,155 1160,112 C1290,76 1370,130 1440,100"
            fill="none"
            stroke="rgba(255, 145, 75, 0.3)"
            strokeWidth="2"
          />
        </svg>
      </div>
      <div ref={waveFrontRef} className="home-page__wave home-page__wave--front">
        <svg
          viewBox="0 0 1440 170"
          preserveAspectRatio="none"
          className="home-page__wave-svg home-page__wave-svg--front"
        >
          <path
            d="M0,90 C150,45 280,115 430,82 C580,50 700,118 860,86 C1020,55 1130,120 1280,84 C1360,65 1410,92 1440,80 L1440,170 L0,170 Z"
            fill="#e3e8ee"
          />
          <path
            d="M0,90 C150,45 280,115 430,82 C580,50 700,118 860,86 C1020,55 1130,120 1280,84 C1360,65 1410,92 1440,80"
            fill="none"
            stroke="rgba(255, 145, 75, 0.22)"
            strokeWidth="2"
          />
        </svg>
      </div>

      <div className="home-page__nav">
        <div className="home-page__brand">
          <span className="home-page__brand-cn">博学小鲤</span>
          <span className="home-page__brand-en">KNOWCARP</span>
        </div>
      </div>

      <div className="home-page__content-outer">
        <div ref={contentRef} className="home-page__content">
          <div className="home-page__eyebrow">
            <span className="home-page__eyebrow-line" />
            <span className="home-page__eyebrow-text">AGENTIC RAG</span>
          </div>

          <div className="home-page__title-en">
            <span className="home-page__title-en-a">KNOW</span>
            <span className="home-page__title-en-b">CARP</span>
          </div>

          <div className="home-page__title-cn">
            <h1 className="home-page__title-cn-text">博学小鲤</h1>
            <span className="home-page__seal">鲤</span>
          </div>

          <p className="home-page__slogan">鲤跃知海 · 智答千问</p>

          <div className="home-page__cta-wrap">
            <a href="/login" onClick={handleCta} className="home-page__cta">
              开始使用<span className="home-page__cta-arrow">→</span>
            </a>
          </div>
        </div>
      </div>
    </div>
  )
}
