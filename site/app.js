const repository = "korolevevgo-hub/ai-agent-cleaner";
const releasesUrl = `https://github.com/${repository}/releases`;
const status = document.querySelector("#release-status");
const hint = document.querySelector("#platform-hint");
const buttons = [...document.querySelectorAll("[data-asset]")];

async function recommendArchitecture() {
  const platform = navigator.userAgentData?.platform || navigator.platform || "";
  const userAgent = navigator.userAgent || "";
  if (!/Mac/i.test(platform + userAgent)) return;

  let architecture;
  if (navigator.userAgentData?.getHighEntropyValues) {
    const values = await navigator.userAgentData.getHighEntropyValues(["architecture"]);
    if (/arm/i.test(values.architecture)) architecture = "arm64";
    if (/x86/i.test(values.architecture)) architecture = "x86_64";
  }
  if (!architecture) {
    hint.textContent = "Not sure? Open Apple menu → About This Mac to check your processor.";
    return;
  }

  const button = document.querySelector(`[data-asset="${architecture}"]`);
  button?.classList.add("recommended");
  hint.textContent = architecture === "x86_64"
    ? "This browser appears to be running on an Intel Mac."
    : "Apple Silicon is recommended for this Mac.";
}

async function loadLatestRelease() {
  try {
    const response = await fetch(`https://api.github.com/repos/${repository}/releases/latest`, {
      headers: { Accept: "application/vnd.github+json" }
    });
    if (!response.ok) throw new Error(`GitHub returned ${response.status}`);

    const release = await response.json();
    for (const button of buttons) {
      const architecture = button.dataset.asset;
      const expectedName = `ai-agent-cleaner-macos-${architecture}.tar.gz`;
      const asset = release.assets.find(item => item.name === expectedName);
      button.href = asset?.browser_download_url || releasesUrl;
    }
    status.textContent = `Latest release: ${release.tag_name}`;
  } catch (error) {
    status.textContent = "The first binary release is being prepared. View Releases for availability.";
    buttons.forEach(button => { button.href = releasesUrl; });
  }
}

recommendArchitecture().catch(() => {});
loadLatestRelease();
