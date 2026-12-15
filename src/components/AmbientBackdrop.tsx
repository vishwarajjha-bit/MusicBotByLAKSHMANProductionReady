import { useEffect, useState } from 'react';

interface AmbientBackdropProps {
  coverUrl?: string;
  primaryColor: string;
  secondaryColor: string;
  isPlaying: boolean;
}

/**
 * Apple Music–style dynamic album-art ambient glow.
 * Projects heavily blurred, saturated light from the active cover artwork and palette behind
 * the frosted Liquid Glass surfaces so light softly diffuses through every card & capsule.
 */
export function AmbientBackdrop({
  coverUrl,
  primaryColor,
  secondaryColor,
  isPlaying,
}: AmbientBackdropProps) {
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [coverUrl]);

  const showArtworkGlow = Boolean(coverUrl && !imgFailed);

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-[#06080e]"
    >
      {/* Static GPU-cached blurred album artwork light field for frosted glass diffusion */}
      {showArtworkGlow && (
        <img
          src={coverUrl}
          alt=""
          referrerPolicy="no-referrer"
          onError={() => setImgFailed(true)}
          className={`absolute inset-0 h-full w-full object-cover scale-125 transition-opacity duration-700 ${
            isPlaying ? 'opacity-[0.42]' : 'opacity-[0.26]'
          }`}
          style={{
            filter: 'blur(40px) saturate(195%) brightness(0.95)',
          }}
        />
      )}

      {/* Dual atmospheric color pools (pure smooth radial gradients — zero extra blur cost) */}
      <div
        className="absolute -top-[22%] -left-[14%] h-[78vh] w-[78vw] rounded-full transition-colors duration-700"
        style={{
          background: `radial-gradient(circle at 45% 45%, ${primaryColor}55 0%, ${primaryColor}20 38%, transparent 72%)`,
        }}
      />
      <div
        className="absolute -bottom-[24%] -right-[12%] h-[76vh] w-[76vw] rounded-full transition-colors duration-700"
        style={{
          background: `radial-gradient(circle at 55% 55%, ${secondaryColor}66 0%, ${primaryColor}24 42%, transparent 74%)`,
        }}
      />

      {/* Deep obsidian scrim so foreground typography stays crisp WCAG AA+ across bright covers */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(circle at 50% 22%, rgba(6, 8, 14, 0.22) 0%, rgba(6, 8, 14, 0.78) 100%)',
        }}
      />
    </div>
  );
}
