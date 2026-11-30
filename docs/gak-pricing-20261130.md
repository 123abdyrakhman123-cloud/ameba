# GAK Price Change 2026-11-30

The common GAK product (including all photo PredGAK subjects) costs 500 som before
2026-11-30 05:00:00 UTC and 1,000 som at and after that instant. This is 11:00:00
in Bishkek. The comparison uses the server's timezone-aware UTC clock for every
price lookup; a restart or automation run at the boundary is not required.

`gak_pricing.py` is the shared source. The bot's canonical access-policy price
lookup and the website's common GAK purchase product both call it. Other subject
prices, existing grants, old purchase records and stored receipt amounts are not
changed. Previously sent Telegram messages are not rewritten.

Both price-only images extend the verified PredGAK r2 images; no other application
changes or data migrations are introduced. The legacy Mini App uses its server
price instead of a hardcoded 500-som label.

Boundary tests cover the microsecond before the change, the exact instant, the
Bishkek offset, later dates, GAK canonical keys and unaffected individual prices.

Bot image: registry.fly.io/ameba-bot@sha256:793461b02f2c7f3cfa45139a5e00e3fe08adb35c074cb7e613df6a5b84910437

Web image: registry.fly.io/ameba-web-prod@sha256:651309e73861728463da9d6bbcfc53f64d6fe241a5f745df2c746c5bc20cfda0
