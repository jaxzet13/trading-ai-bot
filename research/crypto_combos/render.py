"""Build dashboard/crypto_combos.html from research/crypto_combos/results.json + quotes.jsonl (Nov 29 2026)."""
import json
import re
from pathlib import Path

R = json.load(open("research/crypto_combos/results.json"))
Q = [json.loads(l) for l in open("research/crypto_combos/quotes.jsonl")]
Q = [q for q in Q if q.get("quote_price_to_buy")]
t = R["combos"]["thr_0.04"]
mt = R["move_together"]["by_legs"]
src = Path("dashboard/sports_study.html").read_text()
style = re.search(r"<style>.*?</style>", src, re.S).group(0)
pct = lambda x: f"{x:+.0f}%".replace("-", "&minus;")
rows = ""
for k in (2, 3, 4, 5):
    b = t[f"k{k}"]
    rows += (f"<tr><td>{k} legs</td><td class='num'>{b['combos']}</td><td class='num'>{100 * b['hit_rate']:.0f}%</td>"
             f"<td class='num'>{100 * b['model_hit_rate_if_independent']:.0f}%</td>"
             + "".join(f"<td class='num'>{pct(b[f'margin_{m}']['return_per_dollar_pct'])}</td>" for m in (0, 10, 25, 50)) + "</tr>")
qrows = "".join(
    f"<tr><td>{q['k']} legs, all {q['side'].upper()}</td><td class='num'>{100 * q['product_of_asks']:.2f}&cent;</td>"
    f"<td class='num'>{100 * q['quote_price_to_buy']:.1f}&cent;</td><td class='num'>{q['quote_over_product']:g}&times;</td></tr>" for q in Q)
page = f"""<title>Crypto Combos Test</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;600&family=Unbounded:wght@500;700&display=swap">
{style}
<main>
  <section>
    <div class="eyebrow">Kalshi combos &middot; 15-minute crypto &middot; separate research, no live changes &middot; updated {R['updated']}</div>
    <h1>Combos look huge on paper. The market makers already price it in.</h1>
    <p class="lead">Our crypto model's bets, stacked into 2 to 5-leg combos, made +62% to +976% a dollar when priced at the product of the legs. But real quotes from Kalshi's market makers are 1.2&times; to thousands of times that product, because they know the coins move together.</p>
    <div class="facts">
      <div><b>{mt['9']['all_up_vs_independent']:g}&times;</b><span>how much likelier all 9 coins finish up together than independent odds say</span></div>
      <div><b>{R['move_together']['windows']:,}</b><span>15-minute windows measured</span></div>
      <div><b>{R['days']}</b><span>unseen test days</span></div>
    </div>
  </section>
  <section>
    <h2>1. The coins move together</h2>
    <p>For the same 15-minute window, the chance that 2 coins both finish up is {mt['2']['all_up_vs_independent']:g}&times; the independent estimate, 3 coins {mt['3']['all_up_vs_independent']:g}&times;, 5 coins {mt['5']['all_up_vs_independent']:g}&times;, all 9 coins {mt['9']['all_up_vs_independent']:g}&times;. Down is the same. A combo is not a long shot the way the product of the prices says.</p>
  </section>
  <section>
    <h2>2. Backtest: the model's bets as combos</h2>
    <p>Legs are the live model's own out-of-sample bets (4&cent; bar), the most confident 2 to 5 that fire in the same window. Return per $1 staked if the combo costs the product of the legs plus a margin, after Kalshi's fee. Same bets one by one: +5.4&cent; a bet.</p>
    <div class="tw"><table>
      <thead><tr><th>Combo</th><th class="num">Combos</th><th class="num">Hit rate</th><th class="num">If independent</th><th class="num">+0% price</th><th class="num">+10%</th><th class="num">+25%</th><th class="num">+50%</th></tr></thead>
      <tbody>{rows}</tbody>
    </table></div>
    <p class="mute">Hit rates are 2 to 6 times what independence predicts, which is the same fact as section 1. This table is a best case: it only holds if a market maker sells the combo near the product of the legs.</p>
  </section>
  <section>
    <h2>3. What market makers really quote</h2>
    <p>I asked for quotes on combos of the crypto markets open at the time and cancelled the request every time. Nothing was bought. Price to buy 1 contract against the product of the legs' asks:</p>
    <div class="tw"><table>
      <thead><tr><th>Combo</th><th class="num">Product of legs</th><th class="num">Real quote</th><th class="num">Quote &divide; product</th></tr></thead>
      <tbody>{qrows}</tbody>
    </table></div>
    <p class="mute">A 9-leg all-YES combo is quoted at 18.5&cent;, not 2.5&cent;. The big winner on Kalshi's feed paid 1,648 times its cost; that is a lottery ticket, not evidence of a mispriced market.</p>
  </section>
  <section>
    <h2>Verdict</h2>
    <div class="note"><p>Not ready for real money. The paper profits come from an assumption (independent pricing) that Kalshi's quotes contradict. The honest test is a forward one: record real quotes for combos made from the model's actual signals and score them on what happens next, with no money. That is the next step if you want it.</p></div>
  </section>
</main>
"""
Path("dashboard/crypto_combos.html").write_text(page)
print("wrote dashboard/crypto_combos.html")
