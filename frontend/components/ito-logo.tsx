type ItoLogoProps = {
  compact?: boolean;
  inverse?: boolean;
};

export function ItoLogo({ compact = false, inverse = false }: ItoLogoProps) {
  return (
    <span
      className={`ito-logo${compact ? " ito-logo--compact" : ""}${inverse ? " ito-logo--inverse" : ""}`}
      role="img"
      aria-label="ITO"
    >
      <img
        className="ito-logo__image"
        src={inverse ? "/ito-assets/brand/ito-logo-negative.svg" : "/ito-assets/brand/ito-logo-primary.svg"}
        alt=""
        aria-hidden="true"
      />
    </span>
  );
}
