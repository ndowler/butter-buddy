"""Phase-3 eye test harness: drive the renderer from the network or keyboard.

Opens the eye renderer and a TCP control server. Send a tag name (one per line)
to any connected socket and the eyes transition to it. Number keys 0-9 cycle the
states locally. Lets you verify all 10 states + transitions with no brain.

    python body/tools/eye_test_harness.py            # windowed
    python body/tools/eye_test_harness.py --fullscreen
    echo happy | nc 127.0.0.1 8770                    # drive it remotely
"""

from __future__ import annotations

import argparse
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # body/
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

import eye_states as es  # noqa: E402
from eyes import EyeRenderer  # noqa: E402

HOST, PORT = "0.0.0.0", 8770
STATES = list(es.STATE_CONFIGS.keys())


def serve(renderer: EyeRenderer) -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(5)
    print(f"[harness] TCP control on {HOST}:{PORT} — send a tag name per line")
    print(f"[harness] valid tags: {', '.join(STATES)}")
    while True:
        conn, _ = srv.accept()
        with conn:
            for line in conn.makefile("r"):
                tag = line.strip().lower()
                if tag in es.STATE_CONFIGS:
                    renderer.set_emotion(tag)
                    print(f"[harness] -> {tag}")
                    conn.sendall(f"ok {tag}\n".encode())
                elif tag:
                    conn.sendall(f"unknown tag {tag!r}\n".encode())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fullscreen", action="store_true")
    args = ap.parse_args()

    import pygame

    renderer = EyeRenderer({"width": 1024, "height": 600})
    threading.Thread(target=serve, args=(renderer,), daemon=True).start()

    pygame.init()
    flags = pygame.FULLSCREEN if args.fullscreen else 0
    screen = pygame.display.set_mode((1024, 600), flags)
    pygame.display.set_caption("Buddy — eye test harness")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("monospace", 18)

    running = True
    while running:
        dt = clock.tick(60) / 1000.0
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (
                ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE
            ):
                running = False
            elif ev.type == pygame.KEYDOWN and pygame.K_0 <= ev.key <= pygame.K_9:
                idx = ev.key - pygame.K_0
                if idx < len(STATES):
                    renderer.set_emotion(STATES[idx])
        renderer.set_audio_level(0.5)
        renderer.update(dt)
        renderer.render(screen)
        label = font.render(
            f"{renderer._target_name}   (0-9 = state, esc = quit)", True, (150, 200, 255)
        )
        screen.blit(label, (12, 12))
        pygame.display.flip()
    pygame.quit()


if __name__ == "__main__":
    main()
