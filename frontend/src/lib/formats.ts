import type { PostFormat } from "./api";

export const FORMAT_LABEL: Record<PostFormat, string> = {
  reel: "Reel", video: "Long video", photo: "Photo", text: "Text post", story: "Story", carousel: "Carousel",
};

export const FORMATS: { value: PostFormat; label: string; hint: string }[] = [
  { value: "reel", label: "Reels", hint: "20-60 s vertical video. Every selected platform." },
  { value: "video", label: "Long videos", hint: "3-6 min landscape video. Facebook." },
  { value: "photo", label: "Photos", hint: "One image with the hook on it. Facebook." },
  { value: "text", label: "Text posts", hint: "A short post that starts a discussion. Facebook." },
  { value: "story", label: "Stories", hint: "Vertical image, visible for 24 hours. Facebook." },
  { value: "carousel", label: "Carousels", hint: "5-8 swipeable slides: lists, steps, myths vs facts. Instagram and Facebook." },
];
