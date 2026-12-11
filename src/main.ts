import './ui/style.css';
import { Game } from './core/Game';

const canvas = document.getElementById('game-canvas') as HTMLCanvasElement;
const ui = document.getElementById('ui-root') as HTMLElement;

function unsupported(msg: string) {
  ui.innerHTML = `<div class="screen error-screen"><div class="pause-panel"><h2>Unable to start</h2><p>${msg}</p></div></div>`;
}

const probe = document.createElement('canvas').getContext('webgl2');
if (!probe) {
  unsupported('This game needs WebGL 2. Please update your browser (Safari 15+, Chrome, Edge or Firefox).');
} else {
  const game = new Game(canvas, ui);
  game.init().catch((e) => {
    console.error(e);
    unsupported(String(e));
  });
}
