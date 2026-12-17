"use client";

// Small line icons (24px grid, stroke = currentColor).
const Icon = ({ d }) => (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
);
const ICONS = {
  map: <Icon d={<><path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z" /><path d="M9 4v14M15 6v14" /></>} />,
  chat: <Icon d={<path d="M4 5h16v11H9l-5 4V5z" />} />,
  how: <Icon d={<><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5V14M12 17.5v.01" /></>} />,
};

// Slim icon rail: logo, then shortcuts.
export default function Rail({ chatOpen, onChat }) {
  const send = (name) => window.dispatchEvent(new Event(name));
  const items = [
    ["map", "Map: show all airports", () => send("ap:reset-map"), false],
    ["chat", chatOpen ? "Hide the chat" : "Show the chat", onChat, chatOpen],
    ["how", "How the agent works", () => send("ap:open-tools"), false],
  ];
  return (
    <nav className="rail" aria-label="Main">
      <img className="rail-logo" src="/icon.svg" alt="Airport Plumber" width="34" height="34" />
      {items.map(([key, label, onClick, on]) => (
        <button key={key} className={`rail-btn${on ? " on" : ""}`} onClick={onClick}
                title={label} aria-label={label} aria-pressed={key === "chat" ? on : undefined}>{ICONS[key]}</button>
      ))}
    </nav>
  );
}
