import { Head } from "@/components/ui";

export default function Backup() {
  return (
    <>
      <Head title="Backup" note="One file with every school." />
      <section className="panel"><h2>Download a copy of the database</h2><p>Do it every week and keep it somewhere safe: it holds the information of every student in every school. Uploaded documents and logos are in the folder <b>backend/private_media</b>; copy that folder too.</p>
        <a className="button main-button" href="/api/backup">Download backup</a>
        <p style={{ marginTop: "1rem" }}>To restore, stop the system and replace <b>backend/db.sqlite3</b> with the backup file.</p></section>
    </>
  );
}
