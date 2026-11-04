import { useEffect, useRef, useState } from "react";
import { Camera, Check, LockKeyhole, Save, Settings2, UserRound } from "lucide-react";
import { getProfile, updateProfile, uploadAvatar } from "../Actions/ProfileAction.js";

const emptyProfile = {
  role: "",
  experience_level: "",
  work_style: "",
  primary_goal: "",
  preferred_answer_style: "",
  preferences: {
    response_tone: "clear_thoughtful",
    response_detail: "balanced",
    memory_enabled: true,
    personalization_enabled: true,
    custom_instructions: "",
  },
};

export default function ProfileSettings({ mode = "Profile" }) {
  const [profile, setProfile] = useState(emptyProfile);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const avatarInput = useRef(null);

  useEffect(() => {
    getProfile().then((data) => setProfile({ ...emptyProfile, ...data, preferences: { ...emptyProfile.preferences, ...(data?.preferences || {}) } })).catch(() => setMessage("We could not load your profile yet.")).finally(() => setLoading(false));
  }, []);

  const setField = (key, value) => setProfile((current) => ({ ...current, [key]: value }));
  const setPreference = (key, value) => setProfile((current) => ({ ...current, preferences: { ...current.preferences, [key]: value } }));

  const save = async (event) => {
    event.preventDefault();
    setSaving(true); setMessage("");
    try { await updateProfile(profile); setMessage("Your changes are saved."); }
    catch (error) { setMessage(error.message || "Unable to save changes."); }
    finally { setSaving(false); }
  };

  const changeAvatar = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try { const data = await uploadAvatar(file); setProfile((current) => ({ ...current, avatar: data?.avatar || data })); setMessage("Profile photo updated."); }
    catch (error) { setMessage(error.message || "Unable to update your photo."); }
  };

  const isSettings = mode === "Settings";
  return (
    <main className="account-page">
      <div className="account-page-heading"><div><p>Workspace / Account</p><h1>{isSettings ? "Settings" : "Profile"}</h1><span>{isSettings ? "Tune how উপলব্ধি works for you." : "Shape your workspace around the way you think."}</span></div><span className="account-pill">{isSettings ? "Preferences" : "Personal profile"}</span></div>
      <form className="account-layout" onSubmit={save}>
        <aside className="account-sidebar">
          <button type="button" className={!isSettings ? "active" : ""}><UserRound /> Profile</button>
          <button type="button" className={isSettings ? "active" : ""}><Settings2 /> Preferences</button>
          <div className="account-security"><LockKeyhole /><strong>Private by default</strong><span>Your documents and settings are tied to your account.</span></div>
        </aside>
        <section className="account-content">
          <div className="account-card account-identity"><div className="account-card-heading"><div><h2>Identity</h2><p>Tell your assistant a little about you.</p></div><span className="account-card-icon"><UserRound /></span></div><div className="account-avatar-row"><div className="account-avatar">{profile.avatar?.secure_url ? <img src={profile.avatar.secure_url} alt="Profile" /> : <UserRound />}</div><div><strong>Profile photo</strong><small>JPG or PNG, up to 5 MB</small></div><input ref={avatarInput} hidden type="file" accept="image/*" onChange={changeAvatar} /><button type="button" className="account-secondary" onClick={() => avatarInput.current?.click()}><Camera /> Change photo</button></div></div>
          <div className="account-card"><div className="account-card-heading"><div><h2>Working style</h2><p>These details personalize answers and recommendations.</p></div></div><div className="account-fields"><label>Role<input value={profile.role || ""} onChange={(event) => setField("role", event.target.value)} placeholder="e.g. Product designer" /></label><label>Experience level<select value={profile.experience_level || ""} onChange={(event) => setField("experience_level", event.target.value)}><option value="">Choose level</option><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select></label><label>Work style<input value={profile.work_style || ""} onChange={(event) => setField("work_style", event.target.value)} placeholder="e.g. Curious and structured" /></label><label>Primary goal<input value={profile.primary_goal || ""} onChange={(event) => setField("primary_goal", event.target.value)} placeholder="What do you want to achieve?" /></label></div></div>
          <div className="account-card"><div className="account-card-heading"><div><h2>Response preferences</h2><p>Choose the tone and depth you prefer.</p></div></div><div className="account-fields"><label>Answer style<select value={profile.preferred_answer_style || ""} onChange={(event) => setField("preferred_answer_style", event.target.value)}><option value="">Choose style</option><option value="concise">Concise</option><option value="balanced">Balanced</option><option value="detailed">Detailed</option></select></label><label>Response tone<select value={profile.preferences.response_tone} onChange={(event) => setPreference("response_tone", event.target.value)}><option value="clear_thoughtful">Clear and thoughtful</option><option value="direct">Direct</option><option value="warm">Warm and conversational</option></select></label></div><label className="account-textarea">Custom instructions<textarea value={profile.preferences.custom_instructions || ""} onChange={(event) => setPreference("custom_instructions", event.target.value)} placeholder="Anything your assistant should keep in mind?" rows="4" /></label><label className="account-toggle"><input type="checkbox" checked={Boolean(profile.preferences.memory_enabled)} onChange={(event) => setPreference("memory_enabled", event.target.checked)} /><span>Use memory across conversations</span></label></div>
          <div className="account-actions"><span role="status">{message && <><Check /> {message}</>}</span><button className="account-primary" disabled={loading || saving} type="submit"><Save /> {saving ? "Saving..." : "Save changes"}</button></div>
        </section>
      </form>
    </main>
  );
}
