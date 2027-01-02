import { useEffect } from 'react';
import PropTypes from 'prop-types';

export default function SEO({
  title = 'SpendSmart — Your Personal Money Journal',
  description = 'Track income and expenses, manage budgets and savings goals, and see your financial picture at a glance.',
  keywords = 'expense tracker, personal finance, budgeting, savings goals, money management',
  url,
  image = '/icon-512.png',
  schema = null,
  type = 'website',
  twitterCard = 'summary_large_image',
  index = true,
}) {
  useEffect(() => {
    document.title = title;
    const origin = window.location.origin;
    const pageUrl = url || origin + window.location.pathname;
    const pageImage = image.startsWith('http') ? image : origin + image;

    const setMeta = (attribute, key, content) => {
      let element = document.head.querySelector(`meta[${attribute}="${key}"]`);
      if (!element) {
        element = document.createElement('meta');
        element.setAttribute(attribute, key);
        document.head.appendChild(element);
      }
      element.setAttribute('content', content);
    };

    setMeta('name', 'description', description);
    setMeta('name', 'keywords', keywords);
    setMeta('name', 'robots', index ? 'index, follow, max-image-preview:large' : 'noindex, nofollow, noarchive');
    setMeta('name', 'googlebot', index ? 'index, follow, max-image-preview:large' : 'noindex, nofollow, noarchive');
    setMeta('property', 'og:type', type);
    setMeta('property', 'og:title', title);
    setMeta('property', 'og:description', description);
    setMeta('property', 'og:url', pageUrl);
    setMeta('property', 'og:site_name', 'SpendSmart');
    setMeta('property', 'og:image', pageImage);
    setMeta('property', 'og:locale', 'en_IN');
    setMeta('name', 'twitter:card', twitterCard);
    setMeta('name', 'twitter:title', title);
    setMeta('name', 'twitter:description', description);
    setMeta('name', 'twitter:image', pageImage);

    let canonical = document.head.querySelector('link[rel="canonical"]');
    if (!canonical) {
      canonical = document.createElement('link');
      canonical.setAttribute('rel', 'canonical');
      document.head.appendChild(canonical);
    }
    canonical.setAttribute('href', index ? pageUrl : origin + '/');

    let schemaElement = document.head.querySelector('script[data-spendsmart-seo="true"]');
    if (schema) {
      if (!schemaElement) {
        schemaElement = document.createElement('script');
        schemaElement.type = 'application/ld+json';
        schemaElement.setAttribute('data-spendsmart-seo', 'true');
        document.head.appendChild(schemaElement);
      }
      schemaElement.textContent = JSON.stringify(schema);
    } else if (schemaElement) {
      schemaElement.remove();
    }

    return () => {
      // Keep the latest route metadata while SPA navigation updates it.
    };
  }, [title, description, keywords, url, image, schema, type, twitterCard, index]);

  return null;
}

SEO.propTypes = {
  title: PropTypes.string,
  description: PropTypes.string,
  keywords: PropTypes.string,
  url: PropTypes.string,
  image: PropTypes.string,
  schema: PropTypes.object,
  type: PropTypes.string,
  twitterCard: PropTypes.string,
  index: PropTypes.bool,
};
