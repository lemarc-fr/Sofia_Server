// Jauge de production (ProductionGaugeCompactCard, ProductionGaugeCard.kt) : arc de 270°,
// dégradé cyan → bleu → indigo.

const START = (135 * Math.PI) / 180;
const SWEEP = (270 * Math.PI) / 180;
const DURATION_MS = 600;

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const easeOut = (x) => 1 - (1 - x) ** 3;

function withAlpha(hex, alpha) {
    const n = parseInt(hex.replace("#", ""), 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

export class Gauge {
    /** @param onFrame appelé à chaque image avec la valeur animée (texte au centre) */
    constructor(canvas, onFrame, { size = 140, stroke = 12 } = {}) {
        this.canvas = canvas;
        this.size = size;
        this.stroke = stroke;
        this.onFrame = onFrame;
        this.progress = 0;
        this.value = 0;
        this.frame = null;
        window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => this.draw());
    }

    set(progress, value) {
        cancelAnimationFrame(this.frame);
        const from = { progress: this.progress, value: this.value };
        if (reducedMotion.matches) {
            this.progress = progress;
            this.value = value;
            this.draw();
            return;
        }
        const began = performance.now();
        const step = (now) => {
            const k = easeOut(Math.min(1, (now - began) / DURATION_MS));
            this.progress = from.progress + (progress - from.progress) * k;
            this.value = from.value + (value - from.value) * k;
            this.draw();
            if (k < 1) this.frame = requestAnimationFrame(step);
        };
        this.frame = requestAnimationFrame(step);
    }

    draw() {
        const dpr = window.devicePixelRatio || 1;
        const canvas = this.canvas;
        const SIZE = this.size;
        const STROKE = this.stroke;
        if (canvas.width !== SIZE * dpr) {
            canvas.width = SIZE * dpr;
            canvas.height = SIZE * dpr;
        }
        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, SIZE, SIZE);
        const style = getComputedStyle(canvas);
        const radius = (SIZE - STROKE) / 2;
        const c = SIZE / 2;
        ctx.lineWidth = STROKE;
        ctx.lineCap = "round";

        ctx.beginPath();
        ctx.arc(c, c, radius, START, START + SWEEP);
        ctx.strokeStyle = withAlpha(style.getPropertyValue("--outline").trim(), 0.2);
        ctx.stroke();

        if (this.progress > 0) {
            const colors = ["--sofia-cyan", "--sofia-blue", "--sofia-indigo", "--sofia-cyan"].map((v) =>
                style.getPropertyValue(v).trim(),
            );
            let gradient;
            if (ctx.createConicGradient) {
                gradient = ctx.createConicGradient(0, c, c);
                colors.forEach((color, i) => gradient.addColorStop(i / (colors.length - 1), color));
            } else {
                gradient = ctx.createLinearGradient(0, SIZE, SIZE, 0);
                colors.slice(0, 3).forEach((color, i) => gradient.addColorStop(i / 2, color));
            }
            ctx.beginPath();
            ctx.arc(c, c, radius, START, START + SWEEP * this.progress);
            ctx.strokeStyle = gradient;
            ctx.stroke();
        }
        this.onFrame(this.value, this.progress);
    }
}
