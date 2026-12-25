#!/usr/bin/env node
/**
 * Headless Three.js (Chrome WebGL) frame renderer for roblox-town.
 * Serves ./ via an ephemeral local HTTP server, renders 1080x1920 frames
 * at 30 fps directly via Chrome DevTools screenshots piped to ffmpeg,
 * and muxes work/final_audio.wav -> output/birthday_monster.mp4.
 */
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import puppeteer from "puppeteer-core";

const ROOT = path.resolve(import.meta.dirname);
const WORK = path.join(ROOT, "work");
const OUT_DIR = path.join(ROOT, "output");
fs.mkdirSync(OUT_DIR, { recursive: true });

const CHROME = [
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
].find((p) => fs.existsSync(p));
if (!CHROME) throw new Error("No Chrome/Edge executable found");

const FFMPEG = process.env.FFMPEG_PATH ||
  "C:\\Users\\afiqi\\AppData\\Local\\Microsoft\\WinGet\\Packages\\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\\ffmpeg-9.1-full_build\\bin\\ffmpeg.exe";

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".png": "image/png",
  ".svg": "image/svg+xml",
};

function startServer() {
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const urlPath = (req.url || "/").split("?")[0];
      if (urlPath === "/favicon.ico") { res.writeHead(204); res.end(); return; }
      const filePath = path.join(ROOT, urlPath === "/" ? "scene.html" : urlPath);
      if (!filePath.startsWith(ROOT) || !fs.existsSync(filePath)) {
        res.writeHead(404);
        res.end("Not found");
        return;
      }
      const ext = path.extname(filePath);
      res.writeHead(200, { "Content-Type": MIME[ext] || "application/octet-stream" });
      fs.createReadStream(filePath).pipe(res);
    });
    server.listen(0, "127.0.0.1", () => resolve(server));
  });
}

async function main() {
  const previewOnly = process.argv.includes("--preview-stills");
  const words = JSON.parse(fs.readFileSync(path.join(WORK, "words_timed.json"), "utf-8"));
  const events = JSON.parse(fs.readFileSync(path.join(WORK, "events.json"), "utf-8"));
  const duration = events.duration || 42.0;
  const fps = 30;
  const totalFrames = Math.round(duration * fps);

  const server = await startServer();
  const port = server.address().port;
  console.log(`SERVER http://127.0.0.1:${port} CHROME=${CHROME}`);

  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: "new",
    defaultViewport: { width: 1080, height: 1920, deviceScaleFactor: 1 },
    args: [
      "--no-sandbox",
      "--disable-setuid-sandbox",
      "--disable-dev-shm-usage",
      "--enable-webgl",
      "--use-gl=angle",
      "--use-angle=swiftshader-webgl",
      "--enable-unsafe-swiftshader",
      "--ignore-gpu-blocklist",
      "--hide-scrollbars",
    ],
  });

  try {
    const page = await browser.newPage();
    page.on("pageerror", (e) => console.error("PAGEERROR:", e));
    page.on("console", (m) => { if (m.type() === "error") console.error("CONSOLE_ERR:", m.text()); });

    await page.goto(`http://127.0.0.1:${port}/scene.html`, { waitUntil: "networkidle0" });
    await page.waitForFunction(() => window.__READY__ === true, { timeout: 20000 });
    await page.evaluate((w, e) => window.loadTimeline(w, e), words, events);

    if (previewOnly) {
      const stillsDir = path.join(WORK, "stills");
      fs.mkdirSync(stillsDir, { recursive: true });
      const shots = [
        [1.4, "01_hook_street.png"],
        [5.8, "02_cake.png"],
        [8.6, "03_royalty.png"],
        [10.2, "04_clock.png"],
        [14.7, "05_cash_car.png"],
        [17.5, "06_countdown.png"],
        [22.1, "07_age18_flip.png"],
        [24.0, "08_monster_flash.png"],
        [28.9, "09_alex_smirk.png"],
        [35.2, "10_monster_froze.png"],
        [37.4, "11_law_granted.png"],
        [40.4, "12_final_question.png"],
      ];
      for (const [t, name] of shots) {
        await page.evaluate((ts) => window.renderAt(ts), t);
        await page.screenshot({ path: path.join(stillsDir, name), type: "png" });
        console.log(`STILL_OK ${name} (t=${t}s)`);
      }
      return;
    }

    const outMp4 = path.join(OUT_DIR, "birthday_monster.mp4");
    const audioWav = path.join(WORK, "final_audio.wav");

    const ff = spawn(FFMPEG, [
      "-y",
      "-f", "image2pipe", "-vcodec", "mjpeg", "-r", String(fps), "-i", "-",
      "-i", audioWav,
      "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
      "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
      "-shortest", "-movflags", "+faststart",
      outMp4,
    ], { stdio: ["pipe", "ignore", "pipe"] });

    ff.stderr.on("data", (d) => {
      const s = d.toString();
      if (s.includes("Error") || s.includes("error")) process.stderr.write(s);
    });

    const t0 = Date.now();
    const client = await page.createCDPSession();
    for (let f = 0; f < totalFrames; f++) {
      const t = f / fps;
      await page.evaluate((ts) => window.renderAt(ts), t);
      const { data } = await client.send("Page.captureScreenshot", { format: "jpeg", quality: 92 });
      const buf = Buffer.from(data, "base64");
      if (!ff.stdin.write(buf)) {
        await new Promise((r) => ff.stdin.once("drain", r));
      }
      if ((f + 1) % 90 === 0 || f + 1 === totalFrames) {
        const el = (Date.now() - t0) / 1000;
        const rate = (f + 1) / el;
        console.log(`FRAME ${f + 1}/${totalFrames} (${((f + 1) / totalFrames * 100).toFixed(1)}%) ${rate.toFixed(1)} fps elapsed=${el.toFixed(1)}s`);
      }
    }
    ff.stdin.end();
    await new Promise((res, rej) => ff.on("close", (code) => code === 0 ? res() : rej(new Error(`ffmpeg exit ${code}`))));
    const sizeMb = (fs.statSync(outMp4).size / 1024 / 1024).toFixed(2);
    console.log(`FINAL_MP4_OK ${outMp4} (${sizeMb} MB)`);
  } finally {
    await browser.close();
    server.close();
  }
}

main().catch((err) => { console.error(err); process.exit(1); });
