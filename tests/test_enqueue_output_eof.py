"""Bounded tests for run_command / enqueue_output EOF handling (text mode)."""
import subprocess
import tempfile
import threading
from queue import Queue, Empty

from chaos_eater.utils.functions import enqueue_output, run_command, CLIDisplayHandler


class TestEnqueueOutputEOF:
    def test_text_mode_eof_does_not_spin_empty_strings(self):
        proc = subprocess.Popen(
            ["echo", "one_line"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
        q: Queue = Queue()
        t = threading.Thread(target=enqueue_output, args=(proc.stdout, q), kwargs={"text_mode": True})
        t.start()
        proc.wait(timeout=5)
        t.join(timeout=5)
        items: list[str] = []
        max_items = 100_000
        while len(items) < max_items:
            try:
                items.append(q.get_nowait())
            except Empty:
                break
        assert len(items) < 10, f"expected few lines, got {len(items)}"
        joined = "".join(items)
        assert "one_line" in joined

    def test_run_command_bounded_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_command('printf "a\\nb\\n"', cwd=tmp, display_handler=CLIDisplayHandler())