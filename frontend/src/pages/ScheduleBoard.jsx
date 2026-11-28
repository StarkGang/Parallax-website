import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, CalendarDays, MapPin } from 'lucide-react';
import { gsap, useGSAP, prefersReducedMotion } from '../lib/motion.js';
import HudFrame from "../components/HudFrame.jsx";
import { mascotSay } from "../components/mascot/mascotSay.js";
import "./ScheduleBoard.css";

function scheduleHoverLine(item) {
  if (!item) return "";
  if (item.start < 12 * 60) {
    return `Morning slot: ${item.title}. Coffee first, obviously.`;
  }
  if (item.start < 16 * 60 + 30) {
    return `${item.title} in the afternoon? Solid pick.`;
  }
  return `Late one: ${item.title}. Still running on fumes?`;
}

const BOOT_LOGO = `${import.meta.env.BASE_URL}images/parallax-logo.webp`;

const MIN_BLOCK = 46;
const HOUR_H = 84;

const TONES = ["blue", "violet", "green", "amber", "rose", "cyan"];

function toneFor(text = "") {
  let hash = 0;
  for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) % 997;
  return TONES[hash % TONES.length];
}

function minutesOf(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.getHours() * 60 + d.getMinutes();
}

function clockLabel(minutes) {
  const h24 = Math.floor(minutes / 60) % 24;
  const mins = minutes % 60;
  const suffix = h24 >= 12 ? "PM" : "AM";
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}${mins ? `:${String(mins).padStart(2, "0")}` : ""} ${suffix}`;
}

function durationLabel(mins) {
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  if (h && m) return `${h}h ${m}m`;
  if (h) return `${h}h`;
  return `${m}m`;
}

function dayName(dateStr, index) {
  const d = new Date(dateStr);
  if (Number.isNaN(d.getTime())) return `Day 0${index + 1}`;
  return d.toLocaleDateString("en-US", { weekday: "long" });
}

function dayNumber(dateStr) {
  const d = new Date(dateStr);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString("en-US", { day: "2-digit", month: "short" });
}

/** Greedy lane packing so overlapping sessions sit side by side. */
function layout(items) {
  const sorted = [...items].sort((a, b) => a.start - b.start || a.end - b.end);
  const lanes = [];
  const placed = sorted.map((item) => {
    let lane = lanes.findIndex((end) => end <= item.start);
    if (lane === -1) {
      lane = lanes.length;
      lanes.push(item.end);
    } else {
      lanes[lane] = item.end;
    }
    return { ...item, lane };
  });
  return { placed, laneCount: Math.max(1, lanes.length) };
}

export default function ScheduleBoard({ days, loading = false }) {
  const [selectedDay, setSelectedDay] = useState("all");
  const [selectedCat, setSelectedCat] = useState("all");
  const boardRef = useRef(null);

  // Head choreography — once per mount.
  useGSAP(
    () => {
      const board = boardRef.current;
      if (!board || prefersReducedMotion() || loading) return;
      const head = board.querySelector('.sched-head');
      if (!head) return;

      gsap.from(head.children, {
        y: 18,
        autoAlpha: 0,
        duration: 0.6,
        ease: 'px-out',
        stagger: 0.08,
        clearProps: 'transform,opacity,visibility',
      });
    },
    { scope: boardRef, dependencies: [loading] },
  );

  // Session blocks pop in a chronological wave — delay derived from each
  // block's own start time, so the day "lights up" morning → evening.
  useGSAP(
    () => {
      const board = boardRef.current;
      if (!board || prefersReducedMotion() || loading) return;

      const blocks = board.querySelectorAll('.sched-block');
      if (blocks.length) {
        const starts = Array.from(blocks).map((el) => Number(el.dataset.start) || 0);
        const min = Math.min(...starts);
        const span = Math.max(1, Math.max(...starts) - min);
        gsap.fromTo(
          blocks,
          { y: 16, scale: 0.92, autoAlpha: 0 },
          {
            y: 0,
            scale: 1,
            autoAlpha: 1,
            duration: 0.5,
            ease: 'px-out',
            delay: (i, el) => ((Number(el.dataset.start) || 0) - min) / span * 0.4,
            stagger: { each: 0.035, from: 'start' },
            overwrite: 'auto',
            clearProps: 'transform,opacity,visibility',
          },
        );
      }

      const dayHeads = board.querySelectorAll('.sched-day-head');
      if (dayHeads.length) {
        gsap.from(dayHeads, {
          y: 10,
          autoAlpha: 0,
          duration: 0.45,
          ease: 'px-out',
          stagger: 0.06,
          clearProps: 'transform,opacity,visibility',
        });
      }

      // Hour gutter labels cascade down the timeline.
      const gutter = board.querySelectorAll('.sched-gutter-label');
      if (gutter.length) {
        gsap.from(gutter, {
          x: -10,
          autoAlpha: 0,
          duration: 0.4,
          ease: 'px-out',
          stagger: 0.04,
          clearProps: 'transform,opacity,visibility',
        });
      }

      // The plain-text agenda below the grid: rows slide in one by one.
      const rows = board.querySelectorAll('.sched-agenda-list li');
      if (rows.length) {
        gsap.from(rows, {
          x: -22,
          autoAlpha: 0,
          duration: 0.5,
          ease: 'px-out',
          stagger: 0.05,
          scrollTrigger: { trigger: rows[0], start: 'top 90%', once: true },
          clearProps: 'transform,opacity,visibility',
        });
      }
    },
    { scope: boardRef, dependencies: [loading, selectedDay, selectedCat, days] },
  );

  // Legend chips: a small pop on every filter click.
  useEffect(() => {
    const board = boardRef.current;
    if (!board || prefersReducedMotion()) return undefined;

    const onChipClick = (event) => {
      const chip = event.target.closest('.sched-legend-chip, .sched-day-tab');
      if (!chip) return;
      gsap.fromTo(
        chip,
        { scale: 0.92 },
        { scale: 1, duration: 0.45, ease: 'elastic.out(1, 0.55)', overwrite: 'auto', clearProps: 'transform' },
      );
    };
    board.addEventListener('click', onChipClick);

    return () => {
      board.removeEventListener('click', onChipClick);
    };
  }, []);

  const model = useMemo(() => {
    const parsedDays = (days || []).map((day, index) => {
      const items = (day.items || [])
        .map((item) => {
          const start = minutesOf(item.startsAt);
          const end = minutesOf(item.endsAt);
          if (start === null) return null;
          return {
            ...item,
            start,
            end: end !== null && end > start ? end : start + 60,
            room: item.room || "Room TBA",
          };
        })
        .filter(Boolean);
      return { ...day, index, items };
    });

    const categories = [
      ...new Set(parsedDays.flatMap((d) => d.items.map((i) => i.category).filter(Boolean))),
    ];

    const filteredDays = parsedDays
      .filter((d) => selectedDay === "all" || d.date === selectedDay)
      .map((d) => ({
        ...d,
        items:
          selectedCat === "all"
            ? d.items
            : d.items.filter((i) => i.category === selectedCat),
      }));

    const starts = filteredDays.flatMap((d) => d.items.map((i) => i.start));
    const ends = filteredDays.flatMap((d) => d.items.map((i) => i.end));
    const from = starts.length ? Math.floor(Math.min(...starts) / 60) * 60 : 9 * 60;
    const to = ends.length ? Math.ceil(Math.max(...ends) / 60) * 60 : 18 * 60;
    const hours = [];
    for (let m = from; m <= to; m += 60) hours.push(m);

    return {
      allDays: parsedDays,
      parsedDays: filteredDays,
      categories,
      from,
      to: Math.max(to, from + 60),
      hours,
    };
  }, [days, selectedDay, selectedCat]);

  const { allDays, parsedDays, categories, from, to, hours } = model;
  const height = ((to - from) / 60) * HOUR_H;
  const total = parsedDays.reduce((sum, d) => sum + d.items.length, 0);
  const rangeLabel =
    allDays.length > 0
      ? `${dayNumber(allDays[0].date)} — ${dayNumber(allDays[allDays.length - 1].date)}`
      : "To be announced";

  return (
    <div ref={boardRef}>
    <HudFrame as="section" className="sched-board" aria-label="Convention timetable">
      {loading ? (
        <div className="sched-boot-overlay" role="status" aria-label="Loading schedule">
          <img src={BOOT_LOGO} alt="Parallax" className="px-loader-logo" />
          <div className="px-win-spinner" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
            <span />
          </div>
        </div>
      ) : null}
      <header className="sched-head">
        <div className="sched-head-left">
          <span className="sched-head-icon" aria-hidden="true">
            <CalendarDays size={19} strokeWidth={1.7} />
          </span>
          <div>
            <h2 className="sched-head-title">The Programme</h2>
            <p className="sched-head-sub">
              {total} {total === 1 ? "session" : "sessions"} · {parsedDays.length}{" "}
              {parsedDays.length === 1 ? "day" : "days"}
            </p>
          </div>
        </div>

        {allDays.length > 1 ? (
          <div className="sched-day-tabs" role="tablist" aria-label="Filter by day">
            <button
              type="button"
              role="tab"
              aria-selected={selectedDay === "all"}
              className={`sched-day-tab${selectedDay === "all" ? " is-active" : ""}`}
              onClick={() => setSelectedDay("all")}
            >
              All Days
            </button>
            {allDays.map((day) => (
              <button
                key={day.date}
                type="button"
                role="tab"
                aria-selected={selectedDay === day.date}
                className={`sched-day-tab${selectedDay === day.date ? " is-active" : ""}`}
                onClick={() => setSelectedDay(day.date)}
              >
                {dayNumber(day.date) || `Day 0${day.index + 1}`}
              </button>
            ))}
          </div>
        ) : (
          <span className="sched-range-pill">{rangeLabel}</span>
        )}
      </header>

      <div
        className="sched-grid"
        style={{ "--hours": hours.length - 1, "--hour-h": `${HOUR_H}px` }}
      >
        <div className="sched-gutter" aria-hidden="true">
          <div className="sched-gutter-spacer" />
          {hours.slice(0, -1).map((m) => (
            <div key={m} className="sched-gutter-label">
              {clockLabel(m)}
            </div>
          ))}
        </div>

        {parsedDays.map((day) => {
          const { placed, laneCount } = layout(day.items);
          return (
            <div className="sched-day" key={day.date}>
              <div className="sched-day-head">
                <span className="sched-day-name">{dayName(day.date, day.index)}</span>
                <span className="sched-day-date">{dayNumber(day.date) || day.label}</span>
              </div>

              <div className="sched-day-track" style={{ height }}>
                {placed.length === 0 ? (
                  <p className="sched-empty">Sessions to be announced.</p>
                ) : (
                  placed.map((item) => {
                    const top = ((item.start - from) / 60) * HOUR_H;
                    const raw = ((item.end - item.start) / 60) * HOUR_H;
                    const blockHeight = Math.max(
                      MIN_BLOCK,
                      Math.min(raw - 6, height - top - 4)
                    );
                    const width = 100 / laneCount;
                    return (
                      <Link
                        key={item.id}
                        to={`/events/${item.slug}`}
                        className={`sched-block tone-${toneFor(item.category || item.title)}`}
                        data-start={item.start}
                        onPointerEnter={() => mascotSay(scheduleHoverLine(item))}
                        style={{
                          top: `${top}px`,
                          height: `${blockHeight}px`,
                          left: `calc(${item.lane * width}% + 2px)`,
                          width: `calc(${width}% - 4px)`,
                        }}
                      >
                        <span className="sched-block-time">
                          {clockLabel(item.start)}
                          <em>{durationLabel(item.end - item.start)}</em>
                        </span>
                        <b className="sched-block-title">{item.title}</b>
                        <span className="sched-block-room">
                          <MapPin size={10} strokeWidth={1.9} />
                          {item.room}
                        </span>
                        <ArrowUpRight
                          size={12}
                          strokeWidth={1.9}
                          className="sched-block-arrow"
                        />
                      </Link>
                    );
                  })
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* small screens: the calendar becomes a plain, scannable agenda */}
      <div className="sched-agenda">
        {parsedDays.map((day) => (
          <section className="sched-agenda-day" key={`agenda-${day.date}`}>
            <header className="sched-agenda-head">
              <h3>{dayName(day.date, day.index)}</h3>
              <span>{dayNumber(day.date) || day.label}</span>
            </header>

            {day.items.length === 0 ? (
              <p className="sched-agenda-empty">Sessions to be announced.</p>
            ) : (
              <ul className="sched-agenda-list">
                {[...day.items]
                  .sort((a, b) => a.start - b.start)
                  .map((item) => (
                    <li key={`row-${item.id}`}>
                      <Link
                        to={`/events/${item.slug}`}
                        className={`sched-agenda-row tone-${toneFor(item.category || item.title)}`}
                        onPointerEnter={() => mascotSay(scheduleHoverLine(item))}
                      >
                        <span className="sched-agenda-time">
                          <b>{clockLabel(item.start)}</b>
                          <em>{durationLabel(item.end - item.start)}</em>
                        </span>
                        <span className="sched-agenda-body">
                          <b>{item.title}</b>
                          <span className="sched-agenda-room">
                            <MapPin size={10} strokeWidth={1.9} />
                            {item.room}
                          </span>
                        </span>
                        <ArrowUpRight size={14} strokeWidth={1.8} />
                      </Link>
                    </li>
                  ))}
              </ul>
            )}
          </section>
        ))}
      </div>

      <footer className="sched-foot">
        <div className="sched-legend" role="group" aria-label="Filter by track">
          <button
            type="button"
            className={`sched-legend-chip${selectedCat === "all" ? " is-active" : ""}`}
            onClick={() => setSelectedCat("all")}
          >
            All tracks
          </button>
          {categories.map((cat) => (
            <button
              key={cat}
              type="button"
              className={`sched-legend-chip tone-${toneFor(cat)}${selectedCat === cat ? " is-active" : ""}`}
              onClick={() => setSelectedCat((prev) => (prev === cat ? "all" : cat))}
            >
              <i aria-hidden="true" />
              <span>{cat}</span>
            </button>
          ))}
        </div>
        <span className="sched-foot-note">Times are live · tap any session for details</span>
      </footer>
    </HudFrame>
    </div>
  );
}
