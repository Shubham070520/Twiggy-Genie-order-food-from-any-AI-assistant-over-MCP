import { useState, type FormEvent } from 'react';
import { api, CITIES, type City, type Diet, type Profile } from '../api';
import { ErrorNote, messageOf } from '../ui';

const DIETS: { value: Diet; label: string; hint: string }[] = [
  { value: 'veg', label: 'Vegetarian', hint: 'No meat, fish or egg' },
  { value: 'eggetarian', label: 'Eggetarian', hint: 'Vegetarian, plus egg' },
  { value: 'jain', label: 'Jain', hint: 'Vegetarian, no root vegetables' },
  { value: 'nonveg', label: 'Non-vegetarian', hint: 'Anything' },
];

const ALLERGENS: { value: string; label: string }[] = [
  { value: 'peanut', label: 'Peanut' },
  { value: 'tree_nut', label: 'Tree nuts' },
  { value: 'dairy', label: 'Dairy' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'egg', label: 'Egg' },
  { value: 'soy', label: 'Soy' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'fish', label: 'Fish' },
];
const LISTED = new Set(ALLERGENS.map((a) => a.value));

export function ProfilePage({
  profile,
  setup,
  onSaved,
}: {
  profile: Profile | null;
  setup: boolean;
  onSaved: (profile: Profile) => void;
}) {
  const [city, setCity] = useState<City>(profile?.city ?? 'Bengaluru');
  const [diet, setDiet] = useState<Diet>(profile?.diet ?? 'veg');
  const [allergens, setAllergens] = useState<Set<string>>(
    new Set(profile?.allergens.filter((a) => LISTED.has(a)) ?? []),
  );
  const [other, setOther] = useState(
    profile?.allergens.filter((a) => !LISTED.has(a)).join(', ') ?? '',
  );
  const [budget, setBudget] = useState(profile?.default_budget?.toString() ?? '');
  const [address, setAddress] = useState(profile?.address ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  function toggle(value: string) {
    setAllergens((current) => {
      const next = new Set(current);
      if (next.has(value)) next.delete(value);
      else next.add(value);
      return next;
    });
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setSaved(false);
    const extra = other
      .split(',')
      .map((a) => a.trim())
      .filter(Boolean);
    try {
      const result = await api.saveProfile({
        city,
        diet,
        allergens: [...allergens, ...extra],
        default_budget: budget ? Number(budget) : null,
        address: address.trim() || null,
      });
      setSaved(true);
      onSaved(result);
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className={setup ? 'auth' : 'page'}>
      <div className={setup ? 'auth-card wide' : 'panel'}>
        <h1>{setup ? 'Before your first order' : 'Your profile'}</h1>
        <p className="muted">
          Genie and any assistant you connect follow these rules on every order. Only you can change
          them, here.
        </p>
        <form onSubmit={(event) => void submit(event)} className="form">
          <label>
            City
            <select value={city} onChange={(event) => setCity(event.target.value as City)}>
              {CITIES.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
          <label>
            Delivery address <span className="optional">(optional)</span>
            <input
              value={address}
              maxLength={200}
              autoComplete="street-address"
              placeholder="Leave empty to use the city centre"
              onChange={(event) => setAddress(event.target.value)}
            />
          </label>
          <fieldset>
            <legend>Diet</legend>
            <div className="choices">
              {DIETS.map((option) => (
                <label key={option.value} className="choice">
                  <input
                    type="radio"
                    name="diet"
                    value={option.value}
                    checked={diet === option.value}
                    onChange={() => setDiet(option.value)}
                  />
                  <span>
                    {option.label}
                    <span className="hint">{option.hint}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend>Allergies</legend>
            <div className="choices">
              {ALLERGENS.map((option) => (
                <label key={option.value} className="choice">
                  <input
                    type="checkbox"
                    checked={allergens.has(option.value)}
                    onChange={() => toggle(option.value)}
                  />
                  <span>{option.label}</span>
                </label>
              ))}
            </div>
            <label>
              Anything else <span className="optional">(comma separated)</span>
              <input value={other} onChange={(event) => setOther(event.target.value)} />
            </label>
          </fieldset>
          <label>
            Usual budget per order, in rupees <span className="optional">(optional)</span>
            <input
              type="number"
              inputMode="numeric"
              min={1}
              step={1}
              value={budget}
              onChange={(event) => setBudget(event.target.value)}
            />
          </label>
          {error && <ErrorNote message={error} />}
          {saved && !setup && (
            <p className="success" role="status">
              Saved.
            </p>
          )}
          <button type="submit" className="button" disabled={busy}>
            {busy ? 'Saving…' : setup ? 'Save and start ordering' : 'Save'}
          </button>
        </form>
      </div>
    </main>
  );
}
