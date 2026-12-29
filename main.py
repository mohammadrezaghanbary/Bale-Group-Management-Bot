import logging

from config import bot
import handlers  # ثبت رویدادهای ربات


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)


if __name__ == "__main__":
    bot.run()
