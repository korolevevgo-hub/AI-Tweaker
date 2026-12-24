const hint = document.querySelector("#platform-hint");

async function recommendArchitecture() {
  const platform = navigator.userAgentData?.platform || navigator.platform || "";
  const userAgent = navigator.userAgent || "";
  if (/Windows|Win32/i.test(platform)) {
    document.querySelector('[data-asset="windows"]').classList.add("primary");
    return;
  }
  if (/Linux/i.test(platform) && !/Android/i.test(userAgent)) {
    document.querySelector('[data-asset="linux"]').classList.add("primary");
    return;
  }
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
  button?.classList.add("primary");
  hint.textContent = architecture === "x86_64"
    ? "This browser appears to be running on an Intel Mac."
    : "Apple Silicon is recommended for this Mac.";
}

recommendArchitecture().catch(() => {});
