import { useAppContext } from '../context/dashboardContext';
import { useCallback, useEffect, useState } from 'react';
import { apiService } from '../../services/api';

// Phase 2.2: owned category taxonomy + tags from the API. Falls back
// to the predefined free-text lists when the API is unreachable so
// forms never break.
export function useTaxonomy(kind) {
  const { revision } = useAppContext();
  const [categories, setCategories] = useState([]);
  const [tags, setTags] = useState([]);
  const load = useCallback(async () => {
    try {
      const [catData, tagData] = await Promise.all([
        apiService.collection(`/categories${kind ? `?kind=${kind}` : ''}`, 'categories'),
        apiService.get('/tags'),
      ]);
      setCategories(catData.categories || []);
      setTags(tagData.tags || []);
    } catch {
      setCategories([]);
      setTags([]);
    }
  }, [kind]);
  useEffect(() => { load(); }, [load, revision]);

  const topLevel = categories.filter(c => c.parentId === null);
  const subcategoriesOf = parentName => {
    const parent = topLevel.find(c => c.name.toLowerCase() === (parentName || '').trim().toLowerCase());
    return parent ? categories.filter(c => c.parentId === parent.id) : [];
  };
  return { categories, topLevel, subcategoriesOf, tags, reload: load };
}
