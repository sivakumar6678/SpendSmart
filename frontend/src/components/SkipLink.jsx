import PropTypes from 'prop-types';

/**
 * Skip-to-content link — off-screen until keyboard focus.
 * Place this as the first focusable element inside each top-level page
 * so keyboard users can jump straight to main content.
 */
export default function SkipLink({ href = '#main-content', label = 'Skip to main content', className }) {
  return (
    <a
      href={href}
      className={className || 'spend-skip-link'}
      style={{
        position: 'absolute',
        left: '-999px',
        top: '20px',
        width: '1px',
        height: '1px',
        overflow: 'hidden',
        zIndex: 1000,
      }}
    >
      {label}
    </a>
  );
}

SkipLink.propTypes = {
  href: PropTypes.string,
  label: PropTypes.string,
  className: PropTypes.string,
};
