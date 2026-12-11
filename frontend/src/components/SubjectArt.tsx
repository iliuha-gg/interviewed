import { Icon, subjectStyle } from "./Icon";
const silhouettes: Record<string, string> = {
  db: "M16 19c0-12 54-12 54 0v36c0 12-54 12-54 0z M16 19c0 12 54 12 54 0M16 36c0 12 54 12 54 0",
  box: "m12 24 32-17 30 17v32L44 73 12 56z M12 24l32 18 30-18M44 42v31",
  network: "M10 15h26v21H10zM49 45h26v21H49zM23 36v20h26",
  layers: "m7 27 36-20 36 20-36 20zM9 40l34 19 34-19M9 53l34 19 34-19",
  terminal: "M8 16h70v50H8zM16 25h54M19 36l9 8-9 8m17 0h15",
};
export function SubjectArt({ id }: { id: string }) {
  const [icon] = subjectStyle(id);
  const drawing = silhouettes[icon];
  return (
    <svg className="subject-art" viewBox="0 0 120 100" aria-hidden="true">
      <g
        transform="translate(15 7) rotate(-7 40 40)"
        fill="#789fe2"
        fillOpacity=".22"
        stroke="#c7ddff"
        strokeWidth="2.2"
        strokeLinejoin="round"
      >
        {drawing ? (
          <path d={drawing} />
        ) : (
          <>
            <rect x="9" y="15" width="66" height="52" rx="9" />
            <g transform="translate(23 21)" color="#d6eaff">
              <Icon name={icon} size={40} />
            </g>
          </>
        )}
      </g>
    </svg>
  );
}
