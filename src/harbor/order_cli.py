"""`harbor orders`: list, run, and daemonize the managed order list."""

import signal
import time
from datetime import datetime

from harbor import orderlist, schedule
from harbor.core import error_text


def when(moment, now) -> str:
    if moment is None:
        return ""
    if moment.date() == now.date():
        return f"today {moment:%H:%M}"
    if (moment.date() - now.date()).days == 1:
        return f"tomorrow {moment:%H:%M}"
    return f"{moment:%a %d %b %H:%M}"


def list_orders(settings, io) -> int:
    try:
        order_list = orderlist.load()
    except (OSError, ValueError) as error:
        print(f"harbor: {error}", file=io.err)
        return 2
    now = datetime.now().astimezone()
    if order_list.every or order_list.at:
        print(f"list schedule: {schedule.summarize(order_list.every, order_list.at, order_list.days)}"
              f"  next {when(order_list.next_run(now), now)}", file=io.out)
    if not order_list.orders:
        print("No orders yet. Add them in the desktop app: harbor gui", file=io.out)
        return 0
    for order in order_list.orders:
        next_run = order.next_run(now)
        status = order.last_status or "-"
        deps = f"  after {', '.join(order.depends_on)}" if order.depends_on else ""
        print(f"{order.name:18} {schedule.summarize(order.every, order.at, order.days):32}"
              f" next {when(next_run, now) or '-':16} {status:8}"
              f" {order.provider}/{order.repo or '-'}  {order.prompt.splitlines()[0][:60]}{deps}",
              file=io.out)
    return 0


def run_orders(args, settings, io) -> int:
    try:
        boat = settings.connect()
        if args.all:
            results = orderlist.run_all(boat, settings, log=lambda text: print(text, file=io.err))
        elif args.name:
            results = orderlist.run(boat, settings, [args.name],
                                    log=lambda text: print(text, file=io.err))
        else:
            results = orderlist.run_due(boat, settings,
                                        log=lambda text: print(text, file=io.err))
    except (OSError, ValueError, RuntimeError, TimeoutError) as error:
        print(f"harbor: {error_text(error)}", file=io.err)
        return 1
    if not results:
        print("No orders were due.", file=io.out)
        return 0
    for name, status in results:
        print(f"{status:8} {name}", file=io.out)
    return 0 if all(status == "ok" for _, status in results) else 1


def daemon(settings, io) -> int:
    lock = orderlist.SchedulerLock()
    if not lock.active:
        print("harbor: another order scheduler is running", file=io.err)
        return 1
    log_path = orderlist.LOCK_PATH.parent / "orders.log"

    def log(text: str) -> None:
        line = f"{datetime.now().astimezone():%Y-%m-%d %H:%M:%S}  {text}"
        print(line, file=io.err, flush=True)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a") as handle:
            handle.write(line + "\n")

    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        boat = settings.connect()
    except (OSError, ValueError, RuntimeError) as error:
        lock.release()
        print(f"harbor: {error_text(error)}", file=io.err)
        return 1
    try:
        log("order scheduler started")
        while not stopping:
            try:
                results = orderlist.run_due(boat, settings, log=log)
                for name, status in results:
                    log(f"{name}: {status}")
            except Exception as error:  # noqa: BLE001 - the daemon keeps running
                log(f"run failed: {error_text(error)}")
            for _ in range(30):
                if stopping:
                    break
                time.sleep(1)
    finally:
        lock.release()
        log("order scheduler stopped")
    return 0


def orders_command(args, settings, io) -> int:
    command = getattr(args, "orders_command", None)
    if command in (None, "list"):
        return list_orders(settings, io)
    if command == "run":
        return run_orders(args, settings, io)
    if command == "daemon":
        return daemon(settings, io)
    print(f"harbor: unknown orders command {command}", file=io.err)
    return 2
