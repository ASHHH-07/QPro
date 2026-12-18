import { t } from "./language.js";

// Handle QR images locally, including on installed Web Apps where the OS
// camera may otherwise open the ticket in a different browser profile.
export function setupScanner(page) {
  const scan = page.querySelector("#scan-ticket");
  const input = page.querySelector("#ticket-image");
  const message = page.querySelector("#visitor-result");
  scan.hidden = false;
  scan.addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    input.value = "";
    scan.disabled = true;
    message.textContent = t("Checking ticket…");
    let image;
    try {
      if (file.size > 20 * 1024 * 1024 || !/^image\/(jpeg|png|webp|heic|heif)$/.test(file.type)) throw new Error();
      image = await createImageBitmap(file);
      const scale = Math.min(1, 1600 / Math.max(image.width, image.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.width * scale);
      canvas.height = Math.round(image.height * scale);
      const context = canvas.getContext("2d");
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
      await import("./vendor/jsQR.js");
      const qr = window.jsQR(pixels.data, pixels.width, pixels.height);
      if (!qr || !qr.data.startsWith(location.origin + "/ticket")) throw new Error();
      const path = qr.data.slice(location.origin.length);
      if (!/^\/ticket#(?:[a-f0-9]{32}\.)?[\w-]{43}$/.test(path) &&
          !/^\/ticket\/[a-f0-9]{16}#[\w-]{43}$/.test(path)) throw new Error();
      location.replace(path);
    } catch {
      message.textContent = t("Ticket unavailable") + ". " + t("Please contact reception.");
    } finally {
      image?.close();
      scan.disabled = false;
    }
  });
}
