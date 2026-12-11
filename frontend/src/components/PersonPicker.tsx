import type { Person } from "../types";

interface Props {
  people: Person[];
  current: string;
  onChange: (id: string) => void;
}

export function PersonPicker({ people, current, onChange }: Props) {
  return (
    <nav className="people" aria-label="Sign in as">
      {people.map((person) => (
        <button
          type="button"
          key={person.id}
          className={person.id === current ? "person current" : "person"}
          aria-pressed={person.id === current}
          onClick={() => onChange(person.id)}
          title={`${person.name}, ${person.title}`}
        >
          <span className="avatar">{initials(person.name)}</span>
          <span className="person-text">
            <strong>{person.name.split(" ")[0]}</strong>
            <small>{person.title}</small>
          </span>
        </button>
      ))}
    </nav>
  );
}

function initials(name: string): string {
  return name
    .split(" ")
    .map((part) => part[0])
    .join("");
}
