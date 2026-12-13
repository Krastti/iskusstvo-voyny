import { BoxGeometry, Color, Mesh, MeshBasicMaterial, PerspectiveCamera, Scene, WebGLRenderer } from "three";

const api = document.querySelector<HTMLElement>("#api")!;
const ws = document.querySelector<HTMLElement>("#ws")!;
const webgl = document.querySelector<HTMLElement>("#webgl")!;
const preview = document.querySelector<HTMLElement>("#scene")!;

async function checkApi() {
  const response = await fetch("/api/health");
  if (!response.ok) throw new Error(String(response.status));
  const result = await response.json() as { status: string; sqlite: string };
  api.textContent = result.status === "ok" ? "готово, SQLite " + result.sqlite : "не готов";
}
void checkApi().catch(() => { api.textContent = "недоступен"; });
const socket = new WebSocket((location.protocol === "https:" ? "wss:" : "ws:") + "//" + location.host + "/api/ws");
socket.addEventListener("message", (event) => {
  const result = JSON.parse(String(event.data)) as { type: string };
  ws.textContent = result.type === "ready" ? "готово" : "неожиданный ответ";
});
socket.addEventListener("error", () => { ws.textContent = "недоступен"; });

try {
  const renderer = new WebGLRenderer({ antialias: true });
  renderer.setSize(300, 180);
  const scene = new Scene();
  scene.background = new Color("#202633");
  scene.add(new Mesh(new BoxGeometry(), new MeshBasicMaterial({ color: "#64dcb2" })));
  const camera = new PerspectiveCamera(50, 300 / 180, 0.1, 25);
  camera.position.set(2, 2, 3);
  camera.lookAt(0, 0, 0);
  renderer.render(scene, camera);
  preview.append(renderer.domElement);
  webgl.textContent = "WebGL 2: тестовый куб отрисован.";
} catch {
  webgl.textContent = "WebGL 2 недоступен. API и WebSocket можно проверить отдельно.";
}
