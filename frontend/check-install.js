// "npm run build" needs the packages of package.json. Install them when they are missing,
// so that the command also works right after unpacking or cloning the project.
const { existsSync } = require("node:fs");
const { execSync } = require("node:child_process");
const { join } = require("node:path");

const root = join(__dirname, "..");
const needed = ["tailwindcss", "daisyui", join("@tailwindcss", "cli")];
if (needed.some((name) => !existsSync(join(root, "node_modules", name, "package.json")))) {
  console.log("First build on this computer: installing the packages (needs internet)...");
  execSync("npm install --no-audit --no-fund", { cwd: root, stdio: "inherit" });
}
