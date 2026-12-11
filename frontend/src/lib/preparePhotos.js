export const MAX_PHOTOS = 6;
const MAX_INPUT_BYTES = 30 * 1024 * 1024;
const MAX_EDGE = 1920;
const supported = /\.(jpe?g|png|webp|heic|heif)$/i;

export async function preparePhoto(file) {
  if (!supported.test(file.name)) throw new Error("выберите JPG, PNG, WebP или HEIC");
  if (file.size > MAX_INPUT_BYTES) throw new Error("файл больше 30 МБ");
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    try {
      await image.decode();
    } catch {
      throw new Error("браузер не открыл фото, сохраните его как JPG и попробуйте снова");
    }
    const scale = Math.min(1, MAX_EDGE / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext("2d", { alpha: false });
    if (!context) throw new Error("не удалось подготовить фото");
    context.fillStyle = "#fff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const jpeg = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
    if (!jpeg || jpeg.size > 2 * 1024 * 1024) throw new Error("не удалось уменьшить фото, попробуйте снимок меньшего размера");
    return new File([jpeg], file.name.replace(supported, ".jpg"), { type: "image/jpeg" });
  } finally {
    URL.revokeObjectURL(url);
  }
}
