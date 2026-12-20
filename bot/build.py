"""Build px1.min.js: inline core.js and the current champion (lab/champion.json), then minify."""
import json, os, re, subprocess
H = os.path.dirname(os.path.abspath(__file__))
b = open(f"{H}/bot.js").read(); c = open(f"{H}/core.js").read()
champ = json.load(open(f"{H}/../lab/champion.json"))
b = re.sub(r"/\*__CHAMP__\*/\{.*?\};", "/*__CHAMP__*/" + json.dumps(champ) + ";", b, count=1)
open(f"{H}/worker.js", "w").write(b.replace("/*__CORE__*/", c))
subprocess.run(["npx", "--yes", "esbuild", "worker.js", "--minify", "--format=esm", "--outfile=px1.min.js"], cwd=H, check=True)
s = open(f"{H}/px1.min.js").read().replace("`\n`", '"\\n"').rstrip("\n")
assert "\n" not in s
open(f"{H}/px1.min.js", "w").write(s)
print("built", len(s), "champ v", champ["v"])
